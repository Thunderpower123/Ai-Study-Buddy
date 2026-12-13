import connectDB from "./db/index.js";
import { app } from './app.js';
import { assertEnv } from "./config/env.js";

assertEnv();

connectDB()
  .then(() => {
    app.listen(process.env.PORT || 8000, () => {
      console.log(`Server running at port: ${process.env.PORT}`);
    });
  })
  .catch((err) => {
    console.log("MongoDB connection failed:", err);
  });
