import crypto from "node:crypto";
import mongoose from "mongoose";
import bcrypt from "bcrypt";
import jwt from "jsonwebtoken";

const userSchema = new mongoose.Schema({
    email: {
        type: String,
        required: true,
        unique: true,
        lowercase: true,
        trim: true,
        index: true
    },
    name: {
        type: String,
        required: true,
        trim: true
    },
    password: {
        type: String,
        required: function () {
            return this.provider === "local";
        }
    },
    provider: {
        type: String,
        enum: ["local", "google"],
        default: "local"
    },
    googleId: {
        type: String
    },
    profilePicture: {
        type: String
    },
    emailVerified: {
        type: Boolean,
        default: false
    },
    lastLogin: {
        type: Date
    },
    isProfileComplete: {
        type: Boolean,
        default: false
    }
}, { timestamps: true });

// 🔐 hash password
userSchema.pre("save", async function () {
    if (!this.isModified("password") || !this.password) return;

    this.password = await bcrypt.hash(this.password, 10);
});

// 🔑 compare password
userSchema.methods.isPasswordCorrect = async function (password) {
    return await bcrypt.compare(password, this.password);
};

// 🎟 access token
userSchema.methods.generateAccessToken = function (sid) {
    return jwt.sign(
        {
            _id: this._id,
            email: this.email,
            name: this.name,
            sid: String(sid)
        },
        process.env.ACCESS_TOKEN_SECRET,
        {
            expiresIn: process.env.ACCESS_TOKEN_EXPIRY
        }
    );
};

// 🔁 refresh token
userSchema.methods.generateRefreshToken = function (sid) {
    return jwt.sign(
        // jwtid keeps two tokens issued in the same second different
        { _id: this._id, sid: String(sid) },
        process.env.REFRESH_TOKEN_SECRET,
        {
            expiresIn: process.env.REFRESH_TOKEN_EXPIRY,
            jwtid: crypto.randomUUID()
        }
    );
};

export const User = mongoose.model("User", userSchema);