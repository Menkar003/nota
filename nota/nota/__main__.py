import sys

args = sys.argv[1:]
if args and args[0] == "--try-send":
    # для «Файлов»: отдать файлы запущенному плееру; код 3 — плеер не запущен
    from .ctl import send_to_running
    rest = args[1:]
    mode = "play"
    if rest and rest[0] == "--queue":
        mode, rest = "queue", rest[1:]
    sys.exit(0 if send_to_running(rest, mode) else 3)

from .app import main
main()
