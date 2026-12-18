// F16 evidence: run from backend/ with:  node --env-file=.env scripts/explain-history.js
// Prints the winning plan and docs examined for the hot queries. Never prints the connection string.
import mongoose from "mongoose";
import { DB_NAME } from "../src/constants.js";
import { Message } from "../src/models/message.models.js";
import { Session } from "../src/models/session.models.js";
import { Document } from "../src/models/document.models.js";

const stages = (p) => (p ? [p.stage, ...(p.inputStage ? stages(p.inputStage) : [])] : []);

async function show(label, query) {
    const e = await query.explain("executionStats");
    const s = e.executionStats;
    console.log(`${label}: plan=${stages(e.queryPlanner.winningPlan).join(" > ")} ` +
        `examined=${s.totalDocsExamined} returned=${s.nReturned}`);
}

await mongoose.connect(`${process.env.MONGODB_URI}/${DB_NAME}`);
await Promise.all([Message.syncIndexes(), Session.syncIndexes(), Document.syncIndexes()]);

// Sample a session that actually has messages so examined/returned means something
const latest = await Message.findOne().sort({ _id: -1 }).lean();
const session = latest ? await Session.findById(latest.sessionId).lean() : await Session.findOne().lean();
if (!session) { console.log("No sessions in this database; create one first."); process.exit(0); }

await show("history page   ", Message.find({ sessionId: session._id }).sort({ _id: -1 }).limit(51));
await show("session list   ", Session.find({ userId: session.userId }).sort({ createdAt: -1 }));
await show("documents      ", Document.find({ sessionId: session._id }));
await mongoose.disconnect();
