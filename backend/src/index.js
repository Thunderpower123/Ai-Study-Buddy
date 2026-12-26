import mongoose from "mongoose";
import { installShutdown } from "./services/shutdown.js";
import connectDB from "./db/index.js";
import { app } from './app.js';
import { assertEnv } from "./config/env.js";

assertEnv();

connectDB()
  .then(() => {
    const server = app.listen(process.env.PORT || 8000, () => {
      console.log(`Server running at port: ${process.env.PORT}`);
    });
    installShutdown({
      timeoutMs: 135000,
      drain: () => new Promise((resolve, reject) => {
        server.close(error => error ? reject(error) : resolve());
        server.closeIdleConnections?.();
      }),
      disconnect: () => mongoose.disconnect(),
    });
  })
  .catch((err) => {
    console.log("MongoDB connection failed:", err);
    process.exitCode = 1;
  });
