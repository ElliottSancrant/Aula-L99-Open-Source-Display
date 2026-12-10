import assert from "node:assert/strict";
import test from "node:test";
import "../studio/studio_web/alignment.js";

const {placeWidget} = globalThis.L99Alignment;
const rect = (x, y, w = 40, h = 36) => ({x, y, w, h});
const at = (start, x, y, options) => placeWidget(start, x - start.x, y - start.y, options);
const positions = result => Object.fromEntries(result.guides.filter(g => g.gap === undefined)
  .map(g => [g.axis, g.position]));

test("screen edges and centers snap independently and a corner remains inside the LCD", () => {
  const start = rect(20, 30);
  const centered = at(start, 142, 219);
  assert.deepEqual(centered.rect, rect(140, 222));
  assert.deepEqual(positions(centered), {x: 160, y: 240});
  const corner = at(start, 600, 900);
  assert.deepEqual(corner.rect, rect(280, 444));
  assert.deepEqual(positions(corner), {x: 320, y: 480});
  assert.deepEqual(at(start, -100, -100, {bypass: true}), {rect: rect(0, 0), guides: []});
  const odd = at(rect(20, 34, 33, 41), 144, 40);
  assert.equal(odd.rect.x, 144);
  assert.equal(positions(odd).x, 160);
});

test("adjacent edges, like edges, and centers align with peers on independent axes", () => {
  const start = rect(180, 220, 38, 36);
  const result = at(start, 116, 102, {peers: [rect(70, 100, 44, 32)]});
  assert.deepEqual(result.rect, rect(114, 100, 38, 36));
  assert.deepEqual(positions(result), {x: 114, y: 100});
  const centered = at(rect(10, 35, 52, 36), 95, 290, {peers: [rect(80, 122, 80, 38)]});
  assert.equal(centered.rect.x, 94);
  assert.equal(positions(centered).x, 120);
  assert.equal(centered.rect.y, 290);
});

test("nearest wins, then screen, like anchors and a deterministic spatial tiebreak", () => {
  const start = rect(20, 60);
  const peers = [rect(142, 250, 60, 40), rect(93, 320, 40, 36)];
  assert.equal(at(start, 141, 200, {peers}).rect.x, 140);
  assert.equal(at(start, 142, 200, {peers}).rect.x, 142);
  const tied = [rect(84, 315, 80, 40), rect(80, 120, 70, 20)];
  assert.deepEqual(at(start, 82, 200, {peers: tied}), at(start, 82, 200, {peers: tied.toReversed()}));
  assert.equal(at(start, 82, 200, {peers: tied}).rect.x, 80);
});

test("displayed tolerance is five CSS pixels at any zoom, with no orthogonal drift", () => {
  const start = rect(10, 221);
  assert.equal(at(start, 144, 221, {scale: 1}).rect.x, 140);
  assert.equal(at(start, 144, 221, {scale: 2}).rect.x, 144);
  assert.equal(at(start, 147, 221, {scale: 0.5}).rect.x, 140);
  assert.equal(at(start, 151, 221, {scale: 0.5}).rect.x, 151);
  assert.equal(at(start, 144, 221, {scale: 1}).rect.y, 221);
  assert.deepEqual(at(start, 143, 222, {bypass: true}), {rect: rect(143, 222), guides: []});
});

test("equal gaps use nearest overlapping neighbors and return two measured spans", () => {
  const start = rect(5, 8, 54, 30);
  const peers = [rect(18, 140, 56, 44), rect(204, 150, 32, 40), rect(0, 158, 10, 45),
    rect(95, 75, 54, 25)];
  const balanced = at(start, 114, 155, {peers});
  assert.equal(balanced.rect.x, 112);
  assert.deepEqual(balanced.guides.filter(g => g.axis === "x").map(g => [g.start, g.gap]),
    [[74, 38], [166, 38]]);
  // A missing neighbor or a third widget occupying the gap removes the spacing candidate.
  assert.equal(at(start, 114, 155, {peers: peers.slice(1)}).rect.x, 114);
  assert.equal(at(start, 114, 155, {peers: [...peers, rect(105, 157, 10, 20)]})
    .guides.filter(g => g.axis === "x" && g.gap).length, 0);
  const vertical = at(rect(9, 18, 35, 40), 90, 166,
    {peers: [rect(83, 71, 60, 49), rect(74, 248, 90, 43)]});
  assert.deepEqual(vertical.guides.filter(g => g.axis === "y").map(g => [g.start, g.gap]),
    [[120, 44], [204, 44]]);
});

test("aligned edge wins a tie against equal spacing, and unrelated rows cannot attract spacing", () => {
  const start = rect(8, 30, 54, 30);
  const pair = [rect(18, 140, 56, 44), rect(204, 150, 32, 40)];
  const result = at(start, 114, 155, {peers: [...pair, rect(116, 230, 72, 30)]});
  assert.equal(result.rect.x, 116);
  assert.equal(positions(result).x, 116);
  const mismatch = at(start, 114, 155, {peers: [pair[0], rect(204, 281, 32, 40)]});
  assert.equal(mismatch.rect.x, 114);
});

test("corner resize snaps the dragged edges, holds opposite edges and enforces minimum size", () => {
  const start = rect(36, 80, 73, 60), peers = [rect(130, 160, 52, 70)];
  const se = placeWidget(start, 18, 23, {corner: "se", min: [32, 44], peers});
  assert.deepEqual(se.rect, rect(36, 80, 94, 80));
  assert.deepEqual(positions(se), {x: 130, y: 160});
  const nw = placeWidget(start, 100, 200, {corner: "nw", min: [32, 44], peers});
  assert.deepEqual(nw.rect, rect(77, 96, 32, 44));
  const half = placeWidget(start, 49, 82, {corner: "se", peers: []});
  assert.deepEqual(positions(half), {x: 160});
  assert.deepEqual(placeWidget(start, 18, 23, {corner: "se", min: [32, 44], peers, bypass: true}),
    {rect: rect(36, 80, 91, 83), guides: []});
});
