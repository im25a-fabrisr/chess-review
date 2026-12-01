"use strict";

const ICONS = {
  knight: '<path d="M5 20h14v-3.5c0-2.7-1.6-4.8-3.6-6.6L16 5l-3 2-3-3-.4 4L5.5 13l2.6 2.2 3.7-1.4-2.5 3.4H5z"/>',
  cpu: '<rect x="5" y="5" width="14" height="14" rx="3"/><path d="M9 1.5v3m6-3v3M9 19v3.5m6-3.5v3.5M1.5 9h3m-3 6h3m14.5-6h3.5m-3.5 6h3.5"/><rect x="9" y="9" width="6" height="6" rx="1"/>',
  file: '<path d="M7 3h7l4 4v14H6V3zM14 3v5h4M9 13h6m-6 4h6"/>',
  folder: '<path d="M3 7V5h7l2 3h8v3M3 7v12h16l2-8H6l-3 8"/>',
  start: '<path d="M12 3 5 13h6l-1 8 9-11h-7l1-7z"/>',
  flip: '<path d="M20 9a8 8 0 0 0-13-4L4 8m0-5v5h5M4 15a8 8 0 0 0 13 4l3-3m0 5v-5h-5"/>',
  eraser: '<path d="m4 13 9-9 8 8-8 8H9zm4-4 8 8m-3 3h8"/>',
  gear: '<path d="m10 3-.6 2.6a6 6 0 0 0-1.5.9L5.4 6 3.7 9l1.9 1.8a6 6 0 0 0 0 2.4L3.7 15l1.7 3 2.5-.5a6 6 0 0 0 1.5.9L10 21h4l.6-2.6a6 6 0 0 0 1.5-.9l2.5.5 1.7-3-1.9-1.8a6 6 0 0 0 0-2.4l1.9-1.8-1.7-3-2.5.5a6 6 0 0 0-1.5-.9L14 3z"/><circle cx="12" cy="12" r="2.4"/>',
  star: '<path d="m12 2.9 2.8 5.7 6.3.9-4.6 4.5 1.1 6.3-5.6-3-5.6 3 1.1-6.3-4.6-4.5 6.3-.9z"/>',
  bulb: '<path d="M9 18h6m-5 3h4M8.6 15.8c-.2-2.6-3-3.1-3-6.4a6.4 6.4 0 1 1 12.8 0c0 3.3-2.8 3.8-3 6.4M10 11l2 2 2-2"/>',
  right: '<path d="M4 12h15m-6-6 6 6-6 6"/>',
  first: '<path d="M5 5v14m12-13-6 6 6 6"/>',
  previous: '<path d="m14 5-7 7 7 7"/>',
  play: '<path d="m8 5 12 7-12 7z" fill="currentColor" stroke="none"/>',
  pause: '<path d="M9 5v14m6-14v14" stroke-width="3"/>',
  next: '<path d="m10 5 7 7-7 7"/>',
  last: '<path d="M19 5v14M7 6l6 6-6 6"/>',
  down: '<path d="m6 9 6 6 6-6"/>',
  chart: '<path d="M4 19V5m0 14h16M8 15v-3m5 3V8m5 7V6"/>',
  share: '<path d="m8.5 10.8 7-4.1m-7 6.5 7 4.1"/><circle cx="6" cy="12" r="2.5"/><circle cx="18" cy="5" r="2.5"/><circle cx="18" cy="19" r="2.5"/>',
  copy: '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V5a1 1 0 0 0-1-1H5a1 1 0 0 0-1 1v10a1 1 0 0 0 1 1h3"/>',
  like: '<path d="M8 10H4v10h4m0-10 4-7c2 0 2 2 1 6h5a2 2 0 0 1 2 2l-1.5 7a2 2 0 0 1-2 2H8z"/>',
  check: '<path d="m5 12 4 4 10-10"/>',
  book: '<path d="M12 6C9 4.5 6 4.2 3 5v13c3-.8 6-.5 9 1 3-1.5 6-1.8 9-1V5c-3-.8-6-.5-9 1zm0 0v13"/>',
  cross: '<path d="m6 6 12 12M18 6 6 18"/>'
};

const LABELS = {
  Brilliant: "!!", Great: "!", Best: "star", Excellent: "like", Good: "check",
  Book: "book", Inaccuracy: "?!", Mistake: "?", Miss: "cross", Blunder: "??", Forced: "□"
};
const LOCAL_LABELS = Object.keys(LABELS);
const KEY_LABELS = new Set(["Brilliant", "Great", "Inaccuracy", "Mistake", "Miss", "Blunder"]);
const START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR";
const FILES = "abcdefgh";
const SPACE = "http://www.w3.org/2000/svg";
const el = id => document.getElementById(id);

let bridge;
let game;
let reviews = [];
let cells = [];
let ply = 0;
let variation = null;
let variationStep = 0;
let flipped = false;
let playing = null;
let analysing = false;
let viewStats = null;
let userArrows = new Set();
let gesture = null;
let selectedSquare = null;
let practiceRequest = 0;
let practiceError = "";
let boardView = {key: "", fen: "", flipped: false};
const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");

function svgNode(tag, attributes) {
  const node = document.createElementNS(SPACE, tag);
  for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
  return node;
}

function icon(name) {
  const svg = svgNode("svg", {
    viewBox: "0 0 24 24", class: "ui-icon", fill: "none", stroke: "currentColor",
    "stroke-width": "1.9", "stroke-linecap": "round", "stroke-linejoin": "round", "aria-hidden": "true"
  });
  svg.innerHTML = ICONS[name];
  return svg;
}

function setBadge(node, name) {
  node.hidden = !name;
  node.dataset.kind = name || "";
  node.title = name || "";
  node.setAttribute("aria-label", name || "");
  node.replaceChildren();
  if (!name) return;
  const mark = LABELS[name];
  if (ICONS[mark]) node.append(icon(mark));
  else node.textContent = mark;
}

function badge(name, extra = "") {
  const node = document.createElement("span");
  node.className = "badge " + extra;
  setBadge(node, name);
  return node;
}

function fraction(value, minimum, maximum) {
  return Math.max(minimum, Math.min(maximum, value));
}

function positionFor(square) {
  const file = FILES.indexOf(square[0]);
  const rank = Number(square[1]) - 1;
  return flipped ? [7 - file, rank] : [file, 7 - rank];
}

function boardPieces(fen) {
  const ranks = fen.split("/");
  return ranks.flatMap(rank => [...rank].flatMap(symbol =>
    /^[1-8]$/.test(symbol) ? Array(Number(symbol)).fill(null) : [symbol]));
}

function arrow(uci, kind) {
  const [fromX, fromY] = positionFor(uci.slice(0, 2));
  const [toX, toY] = positionFor(uci.slice(2, 4));
  const length = Math.hypot(toX - fromX, toY - fromY);
  if (!length) return;
  const dx = (toX - fromX) / length;
  const dy = (toY - fromY) / length;
  const base = length - .17;
  const tip = length + .18;
  const shape = [[.09, .065], [base, .065], [base, .19], [tip, 0],
    [base, -.19], [base, -.065], [.09, -.065]];
  const points = shape.map(([along, across]) =>
    [fromX + .5 + along * dx - across * dy, fromY + .5 + along * dy + across * dx].join(",")).join(" ");
  el("arrows").append(svgNode("polygon", {points, class: "arrow " + kind}));
}

function currentReview() {
  return ply ? reviews[ply - 1] : null;
}

function currentFen() {
  if (!variation) return game?.positions[ply] || START;
  return variation.steps[variationStep - 1]?.fen || game.positions[variation.origin];
}

function currentPracticeStep() {
  return variation?.manual ? variation.steps[variationStep - 1] : null;
}

function renderArrows() {
  el("arrows").replaceChildren();
  const mode = el("arrows-mode").value;
  const reviewed = currentReview();
  if (variation && !variation.manual && !variationStep && reviewed && mode !== "none") {
    if (mode === "both" && reviewed.playedUci !== variation.uci) arrow(reviewed.playedUci, "played");
    arrow(variation.uci, "best");
  }
  const reply = currentPracticeStep()?.estimate?.uci;
  if (reply && mode !== "none") arrow(reply, "reply");
  for (const move of userArrows) arrow(move, "user");
  if (gesture?.button === 2 && gesture.to && gesture.to !== gesture.from) {
    arrow(gesture.from + gesture.to, "user preview");
  }
  el("clear-arrows").disabled = !userArrows.size;
}

function pieceAsset(piece) {
  return "pieces/" + (piece === piece.toUpperCase() ? "w" : "b") + piece.toUpperCase() + ".svg";
}

function pieceAt(pieces, square) {
  return pieces[(8 - Number(square[1])) * 8 + FILES.indexOf(square[0])];
}

function animateTurn(uci, reverse, oldFen, newFen) {
  if (!uci || reducedMotion.matches) return;
  const from = uci.slice(0, 2);
  const to = uci.slice(2, 4);
  const start = reverse ? to : from;
  const target = reverse ? from : to;
  const oldPieces = boardPieces(oldFen);
  const newPieces = boardPieces(newFen);
  const visualPiece = pieceAt(oldPieces, start);
  const cell = square => el("board").querySelector("[data-square='" + square + "']");
  const size = el("board").clientWidth / 8;
  const duration = 155;
  const easing = "cubic-bezier(.22,.75,.3,1)";
  function slide(source, destination, image) {
    if (!image) return;
    const [x0, y0] = positionFor(source);
    const [x1, y1] = positionFor(destination);
    image.classList.add("sliding");
    image.animate([
      {transform: "translate(" + ((x0 - x1) * size) + "px," + ((y0 - y1) * size) + "px)"},
      {transform: "translate(0,0)"},
    ], {duration, easing}).onfinish = () => image.classList.remove("sliding");
  }
  const moving = cell(target)?.querySelector("img");
  if (!visualPiece || !moving) return;
  slide(start, target, moving);
  if (uci.length === 5) {
    const promoted = moving.src;
    moving.src = pieceAsset(visualPiece);
    setTimeout(() => { moving.src = promoted; }, duration);
  }
  if (/k/i.test(visualPiece) && Math.abs(FILES.indexOf(from[0]) - FILES.indexOf(to[0])) === 2) {
    const kingSide = to[0] === "g";
    const rookFrom = (kingSide ? "h" : "a") + from[1];
    const rookTo = (kingSide ? "f" : "d") + from[1];
    const rookTarget = reverse ? rookFrom : rookTo;
    slide(reverse ? rookTo : rookFrom, rookTarget, cell(rookTarget)?.querySelector("img"));
  }
  let capture = to;
  const earlier = reverse ? newPieces : oldPieces;
  if (/p/i.test(visualPiece) && from[0] !== to[0] && !pieceAt(earlier, to)) capture = to[0] + from[1];
  const taken = pieceAt(earlier, capture);
  if (taken && (taken === taken.toUpperCase()) !== (visualPiece === visualPiece.toUpperCase())) {
    const square = cell(capture);
    if (reverse) {
      square?.querySelector("img")?.animate([{opacity: 0}, {opacity: 1}], {duration});
    } else {
      const fading = document.createElement("img");
      fading.className = "fading-piece";
      fading.src = pieceAsset(taken);
      fading.alt = "";
      square?.append(fading);
      fading.animate([{opacity: .9}, {opacity: 0}], {duration: 115}).onfinish = () => fading.remove();
    }
  }
  cell(target)?.querySelector(".on-square")?.animate(
    [{opacity: 0, transform: "scale(.72)", offset: 0}, {opacity: 0, offset: .46},
     {opacity: 1, transform: "scale(1)"}], {duration: 220, easing});
}

function renderBoard(uci = null, reverse = false) {
  const reviewed = currentReview();
  const move = game && ply ? game.moves[ply - 1] : null;
  const branch = variation ? variation.steps[variationStep - 1] : null;
  const fen = currentFen();
  const played = variation ? branch?.uci : move?.uci;
  const comparing = variation && !variation.manual && !variationStep && reviewed;
  const pieces = boardPieces(fen);
  const board = el("board");
  const fragment = document.createDocumentFragment();
  const highlight = played?.slice(0, 4).match(/../g) || [];
  const comparison = comparing ? reviewed.playedUci.slice(0, 4).match(/../g) : [];
  const key = [fen, flipped, played, comparison.join(""), variation ? "" : reviewed?.label, selectedSquare].join("|");
  if (key !== boardView.key) {
    for (let row = 0; row < 8; row++) {
      for (let col = 0; col < 8; col++) {
        const file = flipped ? 7 - col : col;
        const rank = flipped ? 7 - row : row;
        const square = FILES[file] + (8 - rank);
        const child = document.createElement("div");
        child.className = "square" + ((file + rank) % 2 ? " dark" : "");
        child.dataset.square = square;
        child.classList.toggle("selected", selectedSquare === square);
        if (highlight.includes(square)) child.classList.add("marked");
        if (comparison.includes(square)) child.classList.add("compared");
        const piece = pieces[rank * 8 + file];
        if (piece && /^[pnbrqk]$/i.test(piece)) {
          const img = document.createElement("img");
          img.src = pieceAsset(piece);
          img.alt = "";
          child.append(img);
        }
        if (col === 0) child.append(textNode("span", 8 - rank, "coordinate rank"));
        if (row === 7) child.append(textNode("span", FILES[file], "coordinate file"));
        if (!variation && reviewed && highlight[1] === square) child.append(badge(reviewed.label, "on-square"));
        fragment.append(child);
      }
    }
    board.replaceChildren(fragment);
    if (boardView.fen && boardView.fen !== fen && boardView.flipped === flipped) {
      animateTurn(uci, reverse, boardView.fen, fen);
    }
    boardView = {key, fen, flipped};
  }
  board.setAttribute("aria-label", "Schachbrett · " + (variation ? "Engine-Variante" : move?.name || "Startstellung"));
  renderArrows();
  const first = reviews[0];
  const score = variation ? (variation.manual ? currentPracticeStep()?.estimate : variation) : (
    reviewed ? {evaluation: reviewed.after, points: reviewed.points} : (
    ply === 0 && first ? {evaluation: first.before, points: first.beforePoints} : null));
  const scoreShare = score?.points ?? .5;
  el("meter-fill").style.height = ((flipped ? 1 - scoreShare : scoreShare) * 100) + "%";
  el("meter-score").textContent = score?.evaluation || "";
  el("meter-score").hidden = !score?.evaluation;
}

function renderPractice() {
  const current = currentPracticeStep();
  const info = el("variation-info");
  const reply = current?.estimate;
  el("try-move").hidden = !ply || Boolean(variation);
  el("back-to-game").hidden = !variation?.manual;
  el("reply-play").hidden = !reply?.uci;
  info.hidden = !variation?.manual && !practiceError;
  info.textContent = practiceError || (!current ? "Ziehe eine Figur, um eine Variante zu beginnen." :
    current.outcome ? "Variante endet mit " + current.outcome.text :
    reply?.error || (reply ? "Nach " + current.san + ": " + reply.evaluation + " · beste Antwort " + reply.name :
      "Nach " + current.san + " · Stockfish sucht die beste Antwort …"));
}

function textNode(tag, text, className = "") {
  const node = document.createElement(tag);
  node.className = className;
  node.textContent = text;
  return node;
}

function drawPlayer(id, side) {
  const player = game?.players[side] || {name: side === "white" ? "Weiß" : "Schwarz"};
  const initials = Array.from(player.name.trim()).slice(0, 2).join("").toUpperCase();
  const name = textNode("span", player.name);
  if (player.rating) name.append(textNode("small", player.rating));
  el(id).replaceChildren(textNode("span", initials, "avatar " + side), name);
}

function drawPlayers() {
  drawPlayer("player-top", flipped ? "white" : "black");
  drawPlayer("player-bottom", flipped ? "black" : "white");
}

function scoreCard(side) {
  const player = game.players[side];
  const info = viewStats?.[side];
  const card = textNode("section", "", "score-card");
  const name = textNode("h3", player.name);
  if (player.rating) name.append(textNode("small", "  ·  " + player.rating));
  card.append(name);
  const metrics = textNode("div", "", "metrics");
  const accuracy = info?.accuracy === null || info?.accuracy === undefined ? "–" :
    new Intl.NumberFormat("de-DE", { minimumFractionDigits: 1, maximumFractionDigits: 1 }).format(info.accuracy) + " %";
  const rating = info?.rating ? "≈ " + info.rating.toLocaleString("de-DE") :
    (viewStats ? info.decisions + "/4 Züge" : "–");
  for (const [title, value] of [["Accuracy", accuracy], ["Spiel-Elo", rating]]) {
    const metric = textNode("div", "");
    metric.append(textNode("span", title, "metric-name"));
    const score = textNode("strong", value, "metric-value" + (value.endsWith(" Züge") ? " unrated" : ""));
    score.title = title === "Accuracy" ? "Lokale Annäherung an die Chess.com-Skala" :
      (info?.rating ? info.detail + " · Schätzbereich " + info.low + "–" + info.high + " Elo" :
        "Mindestens vier bewertbare Züge außerhalb der Theorie pro Seite");
    metric.append(score);
    if (title === "Spiel-Elo" && info?.rough) metric.append(textNode("small", "Grobe Schätzung", "metric-note"));
    metrics.append(metric);
  }
  card.append(metrics);
  return card;
}

function renderStats() {
  el("scores").replaceChildren(scoreCard("white"), scoreCard("black"));
  const header = textNode("div", "", "count-row");
  header.append(textNode("span", "Zugnote"), textNode("span", "Weiß"), textNode("span", "Schwarz"));
  const rows = LOCAL_LABELS.map(name => {
    const row = textNode("div", "", "count-row");
    const description = textNode("span", "", "count-label");
    description.append(badge(name), textNode("span", name));
    row.append(description);
    for (const color of ["white", "black"]) {
      row.append(textNode("span", reviews.filter(review => review.label === name && review.color === color).length));
    }
    return row;
  });
  el("counts").replaceChildren(header, ...rows);
}

function makeMoveList() {
  cells = [];
  const rows = new Map();
  for (const [index, move] of game.moves.entries()) {
    if (!rows.has(move.number)) rows.set(move.number, [null, null]);
    rows.get(move.number)[move.color === "white" ? 0 : 1] = [index, move];
  }
  const fragment = document.createDocumentFragment();
  for (const [number, pair] of rows) {
    const row = textNode("div", "", "move-row");
    row.append(textNode("span", number + ".", "move-number"));
    for (const entry of pair) {
      if (!entry) {
        row.append(textNode("span", "–"));
        continue;
      }
      const [index, move] = entry;
      const button = textNode("button", "", "move");
      button.type = "button";
      button.setAttribute("aria-label", move.name);
      button.append(textNode("span", move.san));
      button.addEventListener("click", () => {
        stopPlaying();
        select(index + 1);
      });
      cells[index] = button;
      row.append(button);
    }
    fragment.append(row);
  }
  el("moves").replaceChildren(fragment);
}

function renderGraph() {
  const graph = el("graph");
  graph.replaceChildren(svgNode("line", {x1: 0, x2: 480, y1: 36, y2: 36, class: "axis"}));
  const x = index => 480 * index / Math.max(1, game.moves.length);
  const y = value => 67 - 62 * value;
  if (reviews.length) {
    const points = [{points: reviews[0].beforePoints}, ...reviews];
    const line = points.map((review, index) => (index ? "L" : "M") + x(index) + " " + y(review.points)).join(" ");
    graph.append(svgNode("path", {d: line + " L" + x(points.length - 1) + " 72 L0 72 Z", class: "graph-area"}));
    graph.append(svgNode("path", {d: line, class: "graph-line"}));
    for (const [index, review] of reviews.entries()) {
      if (!KEY_LABELS.has(review.label)) continue;
      const dot = svgNode("circle", {cx: x(index + 1), cy: y(review.points), r: 3.6,
        class: "dot", "data-kind": review.label, "data-ply": index + 1});
      const description = svgNode("title", {});
      description.textContent = game.moves[index].name + " · " + review.label;
      dot.append(description);
      graph.append(dot);
    }
  }
  graph.append(svgNode("line", {x1: x(ply), x2: x(ply), y1: 0, y2: 72, class: "cursor-line"}));
}

function renderCoach() {
  const move = game.moves[ply - 1];
  const review = currentReview();
  setBadge(el("move-badge"), review?.label);
  el("move-title").textContent = move ? move.name + (review ? " · " + review.label : "") : "Startstellung";
  el("move-evaluation").textContent = review?.after || "–";
  el("move-subtitle").textContent = review ?
    ("Gespielt " + review.playedSan + " · Bestzug " + review.bestSan + (review.equivalent ? " (gleichwertig)" : "")) :
    (move ? "Die Bewertung erscheint nach der Analyse dieses Zugs." : "Wähle einen Zug, um ihn anzusehen.");
  el("explanation-text").textContent = review?.explanation || "";
  el("line-text").textContent = review?.lines[0] ? "Beste Variante · " + review.lines[0].name : "";
  el("best").disabled = !review;
  el("best-text").textContent = variation && !variation.manual ? "Zur Partie" : "Bestzug";
  el("explain").disabled = !review;
  el("share").disabled = !review;
  el("reference").disabled = !review;
  el("key-next").disabled = !reviews.some((item, index) => index >= ply && KEY_LABELS.has(item.label));
}

function renderNavigation() {
  const end = variation ? variation.steps.length : game.moves.length;
  const current = variation ? variationStep : ply;
  el("first").disabled = current === 0;
  el("previous").disabled = current === 0;
  el("next").disabled = current === end;
  el("last").disabled = current === end;
  el("play").disabled = current === end && !playing;
  el("position-label").textContent = variation ?
    (variation.manual ? "Freie Variante " : "Engine-Variante ") + variationStep + "/" + end :
    game.moves[ply - 1]?.name || "Startstellung";
  renderPractice();
}

function setExplanation(visible) {
  el("explanation").hidden = !visible;
  el("explain").setAttribute("aria-expanded", visible);
}

function showShare(visible) {
  el("share-panel").hidden = !visible;
  el("reference").setAttribute("aria-expanded", visible);
}

function select(nextPly, scroll = true) {
  const target = fraction(nextPly, 0, game.moves.length);
  const reverse = target < ply;
  const uci = !variation && Math.abs(target - ply) === 1 ? game.moves[Math.min(target, ply)].uci : null;
  if (target !== ply || variation) clearBoardMarks();
  practiceRequest++;
  bridge?.cancelVariation();
  practiceError = "";
  if (target !== ply) {
    setExplanation(false);
    showShare(false);
    el("original").value = "";
    setBadge(el("original-icon"), "");
    el("share").replaceChildren(icon("share"), document.createTextNode(" Vergleich kopieren"));
  }
  cells[ply - 1]?.removeAttribute("aria-current");
  ply = target;
  variation = null;
  variationStep = 0;
  const cell = cells[ply - 1];
  cell?.setAttribute("aria-current", "true");
  if (scroll) cell?.scrollIntoView({block: "nearest", inline: "nearest"});
  renderBoard(uci, reverse);
  renderCoach();
  renderNavigation();
  renderGraph();
}

function addReview(review) {
  reviews[review.index] = review;
  const cell = cells[review.index];
  cell.prepend(badge(review.label));
  cell.setAttribute("aria-label", game.moves[review.index].name + " · " + review.label);
  el("progress").value = reviews.length;
  el("status").textContent = reviews.length + " von " + game.moves.length + " Halbzügen · Tiefe " + review.depth;
  if (review.index + 1 === ply || !ply) renderBoard();
  renderCoach();
  renderGraph();
  if (el("statistics").open) renderStats();
}

function setPlaying(active) {
  const control = el("play");
  control.replaceChildren(icon(active ? "pause" : "play"));
  control.title = active ? "Pause" : "Abspielen";
  control.setAttribute("aria-label", control.title);
}

function stopPlaying() {
  if (playing !== null) {
    clearInterval(playing);
    playing = null;
    setPlaying(false);
  }
}

function step(delta) {
  if (variation) {
    clearBoardMarks();
    practiceError = "";
    const target = fraction(variationStep + delta, 0, variation.steps.length);
    const uci = target !== variationStep ? variation.steps[Math.min(target, variationStep)].uci : null;
    variationStep = target;
    renderBoard(uci, delta < 0);
    renderNavigation();
  } else {
    select(ply + delta);
  }
}

function toEnd(end) {
  stopPlaying();
  if (variation) {
    clearBoardMarks();
    practiceError = "";
    variationStep = end ? variation.steps.length : 0;
    renderBoard();
    renderNavigation();
  } else {
    select(end ? game.moves.length : 0);
  }
}

function nextKey() {
  stopPlaying();
  const index = reviews.findIndex((review, i) => i >= ply && KEY_LABELS.has(review.label));
  if (index >= 0) select(index + 1);
}

function togglePlay() {
  if (playing !== null) {
    stopPlaying();
    renderNavigation();
    return;
  }
  setPlaying(true);
  playing = setInterval(() => {
    step(1);
    if (variation ? variationStep >= variation.steps.length : ply >= game.moves.length) {
      stopPlaying();
      renderNavigation();
    }
  }, 570);
}

function openReview(data) {
  game = data;
  reviews = [];
  viewStats = null;
  ply = 0;
  clearBoardMarks();
  stopPlaying();
  analysing = true;
  el("pgn").value = "";
  el("input-error").hidden = true;
  el("import-panel").hidden = true;
  el("review-panel").hidden = false;
  el("new-pgn").hidden = false;
  el("new-pgn").disabled = true;
  el("cancel").disabled = false;
  el("cancel").textContent = "Abbrechen";
  el("status").classList.remove("error");
  el("status").textContent = "Stockfish wird gestartet …";
  el("result").textContent = game.result;
  el("progress").max = game.moves.length;
  el("progress").value = 0;
  el("statistics").open = false;
  setExplanation(false);
  showShare(false);
  drawPlayers();
  makeMoveList();
  renderStats();
  select(0);
}

function receive(raw) {
  const {type, data} = JSON.parse(raw);
  if (type === "game") openReview(data);
  if (type === "engine") el("engine-name").textContent = data + " · Offline";
  if (type === "move") addReview(data);
  if (type === "finished") {
    analysing = false;
    viewStats = data.stats;
    el("status").textContent = data.status;
    el("status").classList.toggle("error", Boolean(data.error));
    el("cancel").textContent = "Erneut analysieren";
    el("cancel").disabled = false;
    el("new-pgn").disabled = false;
    renderStats();
  }
  if (type === "input-error") {
    el("input-error").textContent = data;
    el("input-error").hidden = false;
  }
  if (type === "copied") {
    el("share").replaceChildren(icon("check"), document.createTextNode(" Kopiert"));
    el("copy").replaceChildren(icon("check"), document.createTextNode(" Kopiert"));
  }
  if (type === "variation-eval" && variation?.manual) {
    const step = variation.steps.find(item => item.request === data.request);
    if (step) {
      step.estimate = data;
      if (currentPracticeStep() === step) {
        renderBoard();
        renderPractice();
      }
    }
  }
}

function clearBoardMarks() {
  userArrows.clear();
  selectedSquare = null;
  gesture = null;
}

function squareAt(event) {
  const rect = el("board").getBoundingClientRect();
  const col = Math.floor((event.clientX - rect.left) / rect.width * 8);
  const row = Math.floor((event.clientY - rect.top) / rect.height * 8);
  if (col < 0 || col > 7 || row < 0 || row > 7) return null;
  return flipped ? FILES[7 - col] + (row + 1) : FILES[col] + (8 - row);
}

function chooseSquare(square) {
  selectedSquare = square;
  for (const cell of el("board").querySelectorAll(".square.selected, [data-square='" + (square || "") + "']")) {
    cell.classList.toggle("selected", cell.dataset.square === square);
  }
}

function playFromBoard(uci) {
  if (!bridge || !game) return;
  const request = ++practiceRequest;
  const origin = variation ? variation.origin : ply;
  const steps = variation ? variation.steps.slice(0, variationStep) : [];
  bridge.tryMove(origin, JSON.stringify(steps.map(step => step.uci)), uci, request, raw => {
    if (request !== practiceRequest) return;
    const result = JSON.parse(raw);
    if (result.promotion) {
      const dialog = el("promotion");
      const names = {q: "Dame", r: "Turm", b: "Läufer", n: "Springer"};
      el("promotion-options").replaceChildren(...result.promotion.map(piece => {
        const choice = textNode("button", names[piece], "secondary");
        choice.addEventListener("click", () => {
          dialog.close();
          if (request === practiceRequest) playFromBoard(uci + piece);
        });
        return choice;
      }));
      dialog.showModal();
      return;
    }
    if (result.error) {
      practiceError = result.error;
      renderPractice();
      return;
    }
    stopPlaying();
    clearBoardMarks();
    practiceError = "";
    if (result.outcome) result.estimate = {evaluation: result.outcome.text, points: result.outcome.points};
    variation = {origin, steps: [...steps, {...result, request}], manual: true};
    variationStep = variation.steps.length;
    renderBoard(result.uci);
    renderCoach();
    renderNavigation();
  });
}

function canPick(square) {
  if (!game || !square) return false;
  const base = variation ? variation.origin : ply;
  const startColor = game.moves[base]?.color || (game.moves.at(-1).color === "white" ? "black" : "white");
  const color = variationStep % 2 ? (startColor === "white" ? "black" : "white") : startColor;
  const piece = boardPieces(currentFen())[(8 - Number(square[1])) * 8 + FILES.indexOf(square[0])];
  return piece && (piece === piece.toUpperCase()) === (color === "white");
}

el("board").addEventListener("pointerdown", event => {
  if (![0, 2].includes(event.button)) return;
  const square = squareAt(event);
  if (!square) return;
  event.preventDefault();
  if (event.button === 0 && !game) return;
  gesture = {id: event.pointerId, button: event.button, from: square, to: square,
    previous: selectedSquare};
  if (event.button === 0 && canPick(square)) chooseSquare(square);
  if (event.isTrusted) el("board").setPointerCapture(event.pointerId);
});
el("board").addEventListener("pointermove", event => {
  if (!gesture || gesture.id !== event.pointerId) return;
  gesture.to = squareAt(event);
  if (gesture.button === 2) renderArrows();
});
el("board").addEventListener("pointerup", event => {
  if (!gesture || gesture.id !== event.pointerId) return;
  const {button, from, previous} = gesture;
  const to = squareAt(event);
  gesture = null;
  if (button === 2) {
    if (to && from !== to) {
      const key = from + to;
      if (!userArrows.delete(key)) userArrows.add(key);
    }
    renderArrows();
    return;
  }
  if (to && from !== to && canPick(from)) {
    chooseSquare(null);
    playFromBoard(from + to);
  } else if (to && previous && to !== previous && !canPick(to)) {
    chooseSquare(null);
    playFromBoard(previous + to);
  } else if (!to || !canPick(to) || to === previous) {
    chooseSquare(null);
  }
});
el("board").addEventListener("pointercancel", () => {
  gesture = null;
  renderArrows();
});
el("board").addEventListener("contextmenu", event => event.preventDefault());
el("clear-arrows").addEventListener("click", () => {
  userArrows.clear();
  renderArrows();
});
el("try-move").addEventListener("click", () => {
  stopPlaying();
  clearBoardMarks();
  practiceError = "";
  variation = {origin: ply - 1, manual: true, steps: []};
  variationStep = 0;
  renderBoard();
  renderCoach();
  renderNavigation();
});
el("reply-play").addEventListener("click", () => {
  const reply = currentPracticeStep()?.estimate?.uci;
  if (reply) playFromBoard(reply);
});
el("back-to-game").addEventListener("click", () => select(ply, false));

for (const node of document.querySelectorAll("[data-icon]")) node.append(icon(node.dataset.icon));
for (const name of Object.keys(LABELS)) {
  const option = textNode("option", name);
  option.value = name;
  el("original").append(option);
}
renderBoard();
drawPlayers();

el("flip").addEventListener("click", () => {
  flipped = !flipped;
  drawPlayers();
  renderBoard();
});
el("arrows-mode").addEventListener("change", () => renderBoard());
el("start").addEventListener("click", () => bridge?.importPgn(el("pgn").value));
el("open-file").addEventListener("click", () => bridge?.openPgn());
el("new-pgn").addEventListener("click", () => {
  if (analysing) return;
  stopPlaying();
  bridge?.clearGame();
  clearBoardMarks();
  game = null;
  reviews = [];
  variation = null;
  ply = 0;
  el("review-panel").hidden = true;
  el("new-pgn").hidden = true;
  el("import-panel").hidden = false;
  renderBoard();
  drawPlayers();
  el("pgn").focus();
});
el("cancel").addEventListener("click", () => {
  if (!analysing) {
    bridge?.retry();
    return;
  }
  el("cancel").disabled = true;
  el("status").textContent = "Analyse wird abgebrochen …";
  bridge?.cancel();
});
el("best").addEventListener("click", () => {
  stopPlaying();
  if (variation && !variation.manual) {
    select(ply, false);
    return;
  }
  const line = currentReview()?.lines[0];
  if (!line) return;
  practiceRequest++;
  bridge?.cancelVariation();
  clearBoardMarks();
  practiceError = "";
  variation = {...line, origin: ply - 1};
  variationStep = 0;
  renderBoard();
  renderCoach();
  renderNavigation();
});
el("explain").addEventListener("click", () => setExplanation(el("explanation").hidden));
el("key-next").addEventListener("click", nextKey);
el("previous").addEventListener("click", () => { stopPlaying(); step(-1); });
el("next").addEventListener("click", () => { stopPlaying(); step(1); });
el("first").addEventListener("click", () => toEnd(false));
el("last").addEventListener("click", () => toEnd(true));
el("play").addEventListener("click", togglePlay);
el("statistics").addEventListener("toggle", () => {
  if (game && el("statistics").open) renderStats();
});
el("reference").addEventListener("click", () => {
  showShare(el("share-panel").hidden);
  el("copy").replaceChildren(icon("copy"), document.createTextNode(" Kopieren"));
});
el("original").addEventListener("change", event => setBadge(el("original-icon"), event.target.value));
function copySelected() {
  bridge?.copyComparison(ply - 1, el("original").value);
}
el("share").addEventListener("click", copySelected);
el("copy").addEventListener("click", copySelected);
el("graph").addEventListener("click", event => {
  if (!game) return;
  const marker = event.target.dataset.ply;
  const bounds = el("graph").getBoundingClientRect();
  const index = marker ? Number(marker) : Math.round((event.clientX - bounds.left) / bounds.width * game.moves.length);
  stopPlaying();
  select(index);
});
document.addEventListener("keydown", event => {
  if (!game || ["TEXTAREA", "SELECT", "INPUT"].includes(event.target.tagName)) return;
  if (["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) {
    event.preventDefault();
    stopPlaying();
    if (event.key === "Home" || event.key === "End") toEnd(event.key === "End");
    else step(event.key === "ArrowLeft" ? -1 : 1);
  }
  if (event.key === "Escape" && variation) select(ply, false);
});

if (typeof QWebChannel === "function" && typeof qt !== "undefined") {
  new QWebChannel(qt.webChannelTransport, channel => {
    bridge = channel.objects.reviewBridge;
    bridge.message.connect(receive);
  });
} else {
  el("start").disabled = true;
  el("open-file").disabled = true;
  receive(JSON.stringify({type: "input-error", data: "Öffne ChessReview.exe, um Partien lokal mit Stockfish zu analysieren."}));
}
