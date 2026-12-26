import connectDB from "./db/index.js";
import { assertEnv } from "./config/env.js";
import { startIngestWorker } from "./services/ingest-worker.js";
import { installShutdown } from "./services/shutdown.js";
import mongoose from "mongoose";

assertEnv();
await connectDB();
const stop = startIngestWorker();
console.log("Ingest worker running");
installShutdown({ drain: stop, disconnect: () => mongoose.disconnect(), timeoutMs: 1_830_000 });
