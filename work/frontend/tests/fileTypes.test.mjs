import test from "node:test";
import assert from "node:assert/strict";

const { ACCEPT, canAttach, cantAttachReason, fileLook } = await import("../src/work/fileTypes.ts");

test("documents, spreadsheets, decks, data, code, photos and videos can be attached", () => {
  for (const name of ["Contract.PDF", "q3.xlsx", "pitch.pptx", "notes.docx", "sales.csv", "data.json", "app.tsx", "photo.jpg", "clip.mov"]) {
    assert.equal(canAttach(name), true, name);
  }
  assert.ok(ACCEPT.split(",").every(ext => ext.startsWith(".")));
});

test("files Saker can't open get a plain, useful reason before any upload", () => {
  assert.equal(canAttach("old.doc"), false);
  assert.equal(cantAttachReason("old.doc"), "Save it as .docx and attach it again");
  assert.equal(cantAttachReason("budget.xls"), "Save it as .xlsx and attach it again");
  assert.equal(cantAttachReason("photos.zip"), "Unzip it and attach the files inside");
  assert.equal(cantAttachReason("IMG_1.HEIC"), "Save the photo as JPEG and attach it again");
  assert.equal(cantAttachReason("setup.exe"), "Saker can't open .exe files yet");
  assert.equal(cantAttachReason("README"), "Saker can't tell what kind of file this is");
});

test("each file gets the icon of what it is", () => {
  assert.equal(fileLook("a.pdf"), "pdf");
  assert.equal(fileLook("a.xlsx"), "sheet");
  assert.equal(fileLook("a.tsv"), "sheet");
  assert.equal(fileLook("a.pptx"), "slides");
  assert.equal(fileLook("a.py"), "code");
  assert.equal(fileLook("a.md"), "doc");
});

test("the picker accepts exactly what the server reads", async () => {
  const { readFile } = await import("node:fs/promises");
  const server = await readFile(new URL("../../app/services/document_service.py", import.meta.url), "utf8");
  const listed = [...server.matchAll(/"(\.[a-z0-9]+)"/g)].map(m => m[1]);
  for (const ext of ACCEPT.split(",")) assert.ok(listed.includes(ext), `${ext} is accepted by the server`);
});
