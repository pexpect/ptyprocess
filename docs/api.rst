Ptyprocess API
==============

.. module:: ptyprocess

.. autoclass:: PtyProcess

   .. automethod:: spawn

   .. automethod:: read

   .. automethod:: readline

   .. automethod:: write

   .. automethod:: sendcontrol

   .. automethod:: sendeof

   .. automethod:: sendintr

   .. automethod:: getecho

   .. automethod:: waitnoecho

   .. automethod:: setecho

   Window dimensions use rows (height) first, then columns (width),
   for both methods. For example, ``process.setwinsize(24, 80)`` sets a
   24-row, 80-column terminal; ``process.getwinsize()`` returns ``(24, 80)``.

   .. automethod:: getwinsize

   .. automethod:: setwinsize

   .. automethod:: eof

   .. automethod:: isalive

   .. automethod:: wait

   .. automethod:: kill

   .. automethod:: terminate

   .. automethod:: close

.. autoclass:: PtyProcessUnicode
