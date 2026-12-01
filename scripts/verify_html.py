"""Exercise the local HTML review in the Windows WebEngine host."""

from pathlib import Path
import sys
from time import monotonic, sleep

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from chess_review.engine import Profile
from chess_review.web_ui import HtmlReview


def main():
    print("Starting Qt WebEngine", flush=True)
    app = QApplication([])
    window = HtmlReview(Profile(depth=8, nodes=12_000, threads=1))
    window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    window.show()

    def wait_for(predicate, timeout=20):
        deadline = monotonic() + timeout
        while monotonic() < deadline:
            app.processEvents()
            result = predicate()
            if result:
                return result
            sleep(.02)
        raise RuntimeError("Timed out waiting for the HTML review.")

    def js(expression):
        answer = []
        window.page.runJavaScript(expression, lambda result: answer.append([result]))
        return wait_for(lambda: answer)[0][0]

    wait_for(lambda: js("typeof bridge !== 'undefined' && Boolean(bridge)"))
    assert js("document.querySelectorAll('#board img').length") == 32
    wait_for(lambda: js("Array.from(document.querySelectorAll('#board img')).every(img => img.complete && img.naturalWidth)"))
    print("HTML, icons, pieces and local bridge loaded", flush=True)

    js("el('pgn').value = '1. f3 a6 2. g4 e5 3. a3 Qh4# 0-1'; el('start').click()")
    wait_for(lambda: js("el('status').textContent.includes('6 Halbzüge analysiert')"))
    assert window.bridge.engine_name == "Stockfish 19"
    assert js("el('engine-name').textContent") == "Stockfish 19 · Offline"
    assert js("document.querySelectorAll('#moves .badge').length") == 6
    assert js("document.querySelectorAll('#scores .metric-value').length") == 4
    assert js("document.querySelectorAll('#graph .dot').length") > 0
    assert js("select(0); select(1); reducedMotion.matches || !!el('board').querySelector('img.sliding')")
    assert js("document.querySelectorAll('#counts .count-row').length") == 12
    print("Stockfish returned 6 annotated moves", flush=True)

    js("cells[1].click(); el('best').click(); el('explain').click()")
    assert js("document.querySelectorAll('#arrows polygon').length") == 2
    assert js("!el('explanation').hidden && el('line-text').textContent.length > 15")
    js("el('arrows-mode').value = 'best'; el('arrows-mode').dispatchEvent(new Event('change'))")
    assert js("document.querySelectorAll('#arrows polygon').length") == 1
    js("el('flip').click(); el('next').click()")
    assert js("flipped && variationStep === 1")
    js("el('reference').click(); el('original').value = 'Book'; "
       "el('original').dispatchEvent(new Event('change')); el('share').click()")
    wait_for(lambda: "Chess.com-Note: Book" in app.clipboard().text())
    assert js("document.querySelectorAll('#original-icon svg').length") == 1
    js("el('best').click(); el('statistics').open = true; el('last').click()")
    assert js("ply === 6 && variation === null")
    print("Navigation, comparison, flip, explanation and clipboard verified", flush=True)

    js("select(1); el('try-move').click()")
    js("""{
        const rect = el("board").getBoundingClientRect();
        function pointer(kind, square, button) {
            const [col, row] = positionFor(square);
            el("board").dispatchEvent(new PointerEvent(kind, {pointerId: 52, button,
                clientX: rect.left + rect.width * (col + .5) / 8,
                clientY: rect.top + rect.height * (row + .5) / 8}));
        }
        pointer("pointerdown", "d2", 2); pointer("pointerup", "d4", 2);
    }""")
    assert js("userArrows.has('d2d4') && document.querySelectorAll('#arrows .arrow.user').length === 1")
    js("el('clear-arrows').click()")
    assert js("userArrows.size === 0")
    js("""{
        const rect = el("board").getBoundingClientRect();
        function pointer(kind, square) {
            const [col, row] = positionFor(square);
            el("board").dispatchEvent(new PointerEvent(kind, {pointerId: 53, button: 0,
                clientX: rect.left + rect.width * (col + .5) / 8,
                clientY: rect.top + rect.height * (row + .5) / 8}));
        }
        pointer("pointerdown", "e2"); pointer("pointerup", "e4");
    }""")
    wait_for(lambda: js("Boolean(currentPracticeStep()?.uci === 'e2e4' && currentPracticeStep().estimate?.uci)"))
    assert js("game.moves[0].uci === 'f2f3'")
    js("el('reply-play').click()")
    wait_for(lambda: js("variationStep === 2"))
    js("el('back-to-game').click()")
    assert js("variation === null && ply === 1")
    print("Legal drag, Stockfish reply, original game, and right-drag annotation verified", flush=True)
    if len(sys.argv) > 1:
        assert window.grab().save(sys.argv[1])
    window.close()
    wait_for(lambda: window.bridge.worker is None and window.bridge.variation_worker is None)
    app.processEvents()


if __name__ == "__main__":
    main()
