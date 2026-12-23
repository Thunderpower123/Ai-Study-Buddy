import { Router } from "express";
import { verifyJWT } from "../middleware/auth.middleware.js";
import {
    listDocuments,
    deleteDocument,
    openOriginal,
} from "../controllers/document.controller.js";
import { requestUploadUrl, completeUpload, uploadLimits } from "../controllers/direct-upload.controller.js";

const router = Router();

// C2: authenticated metadata request, direct browser upload to the selected provider, then completion.
// No exposed Node route accepts document bytes.
router.get("/documents/upload-limits", verifyJWT, uploadLimits);
router.post("/sessions/:id/documents/presign", verifyJWT, requestUploadUrl);
router.post("/documents/:id/complete", verifyJWT, completeUpload);
router.get("/sessions/:id/documents", verifyJWT, listDocuments);
router.get("/documents/:id/original", verifyJWT, openOriginal);
router.delete("/documents/:id", verifyJWT, deleteDocument);

export default router;

