// Verify disposal of the exact Day 11 fixture and remove its orphaned onboarding record only.
import { readFile, writeFile } from "node:fs/promises";
import mongoose from "mongoose";
import { DB_NAME } from "../src/constants.js";
import { User } from "../src/models/user.models.js";
import { Session } from "../src/models/session.models.js";
import { Document } from "../src/models/document.models.js";
import { Message } from "../src/models/message.models.js";
import { StudentDetails } from "../src/models/studentdetails.models.js";
const state = JSON.parse(await readFile(process.argv[2], "utf8"));
if (state.sessionId !== "6b2f6e4350ce153b3d4d9055" || state.email !== "day13-1c589633-fd14-4096-980c-7bf0f3f476e9@example.invalid") throw new Error("Unexpected fixture identity");
try {
    await mongoose.connect(process.env.MONGODB_URI+"/"+DB_NAME,{serverSelectionTimeoutMS:10000});
    const remaining = {
        sessions: await Session.countDocuments({_id:state.sessionId}),
        documents: await Document.countDocuments({sessionId:state.sessionId}),
        messages: await Message.countDocuments({sessionId:state.sessionId}),
        fixtureAccount: await User.countDocuments({email:state.email}),
    };
    const candidates = await StudentDetails.find({
        education:"UG",stream:"Engineering",courseBranch:"Electrical Engineering",yearOfPassing:2027,
        createdAt:{$gte:new Date("2026-12-26T07:35:00Z"),$lt:new Date("2026-12-26T07:45:00Z")},
    }).lean();
    let orphanProfilesDeleted=0;
    if(candidates.length===1 && !await User.exists({_id:candidates[0].userId})) {
        const row=candidates[0];
        orphanProfilesDeleted=(await StudentDetails.deleteOne({_id:row._id,userId:row.userId,createdAt:row.createdAt})).deletedCount;
    }
    const result={fixtureSessionId:state.sessionId,remaining,orphanProfilesDeleted,studyDocumentsRetained:true};
    await writeFile(process.argv[3],JSON.stringify(result,null,2));
    console.log(JSON.stringify(result));
    if(Object.values(remaining).some(Number)) process.exitCode=1;
} finally {await mongoose.disconnect();}
