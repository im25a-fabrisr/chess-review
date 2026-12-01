import sys

from chess_review.web_ui import main


if __name__ == "__main__":
    if "--classic" in sys.argv:
        from chess_review.ui import main
    raise SystemExit(main())
