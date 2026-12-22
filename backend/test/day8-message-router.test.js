import { test } from "node:test";
import assert from "node:assert/strict";
import { routeMessage, fileStatusAnswer } from "../src/services/message-router.js";

test("routes varied upload state questions locally", () => {
  for (const question of ["I have uploaded a file, isn't it?", "Which files are here?", "Has my PDF processed?", "What is the status of my document?"]) {
    assert.equal(routeMessage(question), "file_status", question);
  }
  assert.equal(routeMessage("Summarize my uploaded file"), "rag");
});

test("status response reflects Mongo document states", () => {
  assert.match(fileStatusAnswer([{filename:"Notes.pdf",status:"processing"}]), /Notes.pdf \(processing\)/);
  assert.match(fileStatusAnswer([]), /no files/i);
});
