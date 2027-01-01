import errno
import fcntl
import os
import time
import select
import tempfile
import sys
import unittest
from unittest.mock import patch
from ptyprocess.ptyprocess import which
from ptyprocess import PtyProcess, PtyProcessUnicode

class PtyTestCase(unittest.TestCase):
    def setUp(self):
        self.cmd = u'echo $ENV_KEY; exit 0\n'
        self.env = os.environ.copy()
        self.env_key = u'ENV_KEY'
        self.env_value = u'env_value'
        self.env[self.env_key] = self.env_value

    def _canread(self, fd, timeout=1):
        return fd in select.select([fd], [], [], timeout)[0]

    def _spawn_sh(self, ptyp, cmd, outp, env_value):
        # given,
        p = ptyp.spawn(['sh'], env=self.env)
        p.write(cmd)

        # exercise,
        while True:
            try:
                outp += p.read()
            except EOFError:
                break

        # verify, input is echo to output
        assert cmd.strip() in outp

        # result of echo $ENV_KEY in output
        assert env_value in outp

        # exit successfully (exit 0)
        assert p.wait() == 0


    def test_spawn_sh(self):
        outp = b''
        self._spawn_sh(PtyProcess, self.cmd.encode('ascii'),
                       outp, self.env_value.encode('ascii'))

    def test_spawn_sh_unicode(self):
        outp = u''
        self._spawn_sh(PtyProcessUnicode, self.cmd,
                       outp, self.env_value)

    def test_quick_spawn(self):
        """Spawn a very short-lived process."""
        # so far only reproducible on Solaris 11, spawning a process
        # that exits very quickly raised an exception at 'inst.setwinsize',
        # because the pty file descriptor was quickly lost after exec().
        PtyProcess.spawn(['true'])

    def test_interrupt_during_exec_handshake(self):
        for fail_cleanup in (None, 'pipe', 'process'):
            with self.subTest(fail_cleanup=fail_cleanup):
                self._interrupt_during_exec_handshake(fail_cleanup)

    def _interrupt_during_exec_handshake(self, fail_cleanup):
        pipes = []
        processes = []
        pty_fds = []
        real_pipe, real_read, real_close = os.pipe, os.read, os.close
        parent_pid = os.getpid()
        interrupt = KeyboardInterrupt("interrupted during exec handshake")

        def tracked_pipe():
            fds = real_pipe()
            pipes.append(fds)
            return fds

        def interrupt_read(fd, size):
            if fd == pipes[0][0]:
                raise interrupt
            return real_read(fd, size)

        def interrupt_close(fd):
            real_close(fd)
            if (fail_cleanup == 'pipe' and os.getpid() == parent_pid
                    and fd == pipes[0][0]):
                raise KeyboardInterrupt("interrupted during cleanup")

        class TrackedProcess(PtyProcess):
            def __init__(self, pid, fd):
                super(TrackedProcess, self).__init__(pid, fd)
                processes.append(self)
                pty_fds.append(fd)

            def close(self, force=True):
                super(TrackedProcess, self).close(force=force)
                if fail_cleanup == 'process':
                    raise RuntimeError("cleanup failed")

        try:
            with patch.object(os, 'pipe', tracked_pipe), \
                    patch.object(os, 'read', interrupt_read), \
                    patch.object(os, 'close', interrupt_close):
                with self.assertRaises(KeyboardInterrupt) as caught:
                    TrackedProcess.spawn([
                        sys.executable, '-c', 'import time; time.sleep(30)'
                    ])

            self.assertIs(caught.exception, interrupt)
            process = processes[0]
            self.assertTrue(process.closed)
            self.assertTrue(process.terminated)
            for fd in (pty_fds[0],) + pipes[0]:
                with self.assertRaises(OSError) as closed_fd:
                    os.fstat(fd)
                self.assertEqual(closed_fd.exception.errno, errno.EBADF)
            with self.assertRaises(ChildProcessError):
                os.waitpid(process.pid, os.WNOHANG)
        finally:
            # Do not leak resources even when running against an unfixed spawn.
            for process in processes:
                PtyProcess.close(process, force=True)
            for pair in pipes:
                for fd in pair:
                    try:
                        os.close(fd)
                    except OSError as e:
                        if e.errno != errno.EBADF:
                            raise

    def test_spawn_unicode_decoding(self):
        p = PtyProcessUnicode.spawn(['printf', '\\344\\272!'], codec_errors='backslashreplace')
        assert p.read() == '\\xe4\\xba!'

    def _interactive_repl_unicode(self, echo):
        """Test Call and response with echo ON/OFF."""
        # given,
        bc = PtyProcessUnicode.spawn(['bc'], echo=echo)
        given_input = u'2+2+2+2+2+2+2+2+2+2+2+2+2+2+2+2+2+2+2+2\n'
        expected_output = u'40'

        # gnu-bc will display a long FSF banner on startup,
        # whereas bsd-bc (on FreeBSD, Solaris) display no
        # banner at all.  To ensure we've read up to our
        # current prompt, read until the response of '2^16' is found.
        time.sleep(1)

        bc.write(u'2^16\n')
        outp = u''
        while self._canread(bc.fd):
            outp += bc.read()
        assert u'65536' in outp

        # exercise,
        bc.write(given_input)

        while self._canread(bc.fd, timeout=2):
            outp += bc.read()

        # with echo ON, we should see our input.
        #
        # note: we cannot assert the reverse: on Solaris, FreeBSD,
        # and OSX, our input is echoed to output even with echo=False,
        # something to do with the non-gnu version of bc(1), perhaps.
        if echo:
            assert given_input.strip() in outp

        # we should most certainly see the result output.
        assert expected_output in outp

        # exercise sending EOF
        bc.sendeof()

        # validate EOF on read
        while True:
            try:
                bc.read()
            except EOFError:
                break

        # validate exit status,
        assert bc.wait() == 0

    @unittest.skipIf(which('bc') is None, "bc(1) not found on this server.")
    def test_interactive_repl_unicode_noecho(self):
        self._interactive_repl_unicode(echo=False)

    @unittest.skipIf(which('bc') is None, "bc(1) not found on this server.")
    def test_interactive_repl_unicode_echo(self):
        self._interactive_repl_unicode(echo=True)

    def test_pass_fds(self):
        with tempfile.NamedTemporaryFile() as temp_file:
            temp_file_fd = temp_file.fileno()
            temp_file_name = temp_file.name

            # Temporary files are CLOEXEC by default
            fcntl.fcntl(temp_file_fd,
                        fcntl.F_SETFD,
                        fcntl.fcntl(temp_file_fd, fcntl.F_GETFD) &
                        ~fcntl.FD_CLOEXEC)

            # You can write with pass_fds
            p = PtyProcess.spawn(['bash',
                                  '-c',
                                  'printf hello >&{}'.format(temp_file_fd)],
                                 echo=True,
                                 pass_fds=(temp_file_fd,))
            p.wait()
            assert p.status == 0

            with open(temp_file_name, 'r') as temp_file_r:
                assert temp_file_r.read() == 'hello'

            # You can't write without pass_fds
            p = PtyProcess.spawn(['bash',
                                  '-c',
                                  'printf bye >&{}'.format(temp_file_fd)],
                                 echo=True)
            p.read() # Read error off child to allow it to terminate nicely
            p.wait()
            assert p.status != 0

            with open(temp_file_name, 'r') as temp_file_r:
                assert temp_file_r.read() == 'hello'
