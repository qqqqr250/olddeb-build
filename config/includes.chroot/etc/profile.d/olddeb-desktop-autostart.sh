# Boot an installed OldDeb straight into the desktop on tty1.
#
# The live session also autologins on tty1, but it has no
# /etc/olddeb/installed marker, so it stays on the text console. On an
# installed system Ctrl+Alt+F2 gives a console; logging out of deshell returns
# to the tty1 shell.
if [ -z "${DISPLAY:-}" ] && [ -z "${OLDEB_NO_AUTOSTART:-}" ] &&
   [ "$(id -u)" -ne 0 ] &&
   [ -e /etc/olddeb/installed ] &&
   [ "$(tty 2>/dev/null)" = /dev/tty1 ]; then
    startx
fi
