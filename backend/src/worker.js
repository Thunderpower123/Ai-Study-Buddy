import connectDB from "./db/index.js";
import { assertEnv } from "./config/env.js";
import { startIngestWorker } from "./services/ingest-worker.js";
import mongoose from "mongoose";

assertEnv();
await connectDB();
const stop = startIngestWorker();
console.log("Ingest worker running");
for (const signal of ["SIGINT", "SIGTERM"]) {
  process.on(signal, async () => {
    stop();
    await mongoose.disconnect();
    process.exit(0);
  });
}
