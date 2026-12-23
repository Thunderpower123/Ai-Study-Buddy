import assert from "node:assert/strict";
import { test } from "node:test";
import { linkCitations, originalDocumentUrl } from "../src/utils/citations.js";

test("inline citation numbers point to the owned original at the cited page", () => {
  const sources = [{ citation: 1, documentId: "doc1", pageStart: 12 }];
  assert.equal(originalDocumentUrl("doc1", 12, "/api"), "/api/documents/doc1/original?page=12");
  assert.equal(linkCitations("The value is 5 [1]. Unknown [2].", sources, "/api"),
    "The value is 5 [1](/api/documents/doc1/original?page=12). Unknown [2].");
});
