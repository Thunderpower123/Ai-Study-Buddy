import { randomUUID } from "node:crypto";
import { v2 as cloudinary } from "cloudinary";
import {
    S3Client, PutObjectCommand, GetObjectCommand, HeadObjectCommand, DeleteObjectCommand,
} from "@aws-sdk/client-s3";
import { getSignedUrl } from "@aws-sdk/s3-request-presigner";
import { ApiError } from "../utils/ApiError.js";
import { MAX_FILE_BYTES } from "./upload-validation.js";

export function currentProvider() {
    const provider = process.env.STORAGE_PROVIDER || "cloudinary";
    if (!["cloudinary", "r2"].includes(provider)) {
        throw new ApiError(503, "Unknown object storage provider");
    }
    return provider;
}

export function assertUploadsEnabled() {
    return currentProvider();
}

export function maxUploadBytes(provider = currentProvider()) {
    if (provider === "r2") return MAX_FILE_BYTES;
    const configuredMb = Number(process.env.CLOUDINARY_MAX_RAW_MB || 10);
    return Number.isFinite(configuredMb) && configuredMb > 0
        ? Math.min(configuredMb * 1000 * 1000, MAX_FILE_BYTES)
        : 10 * 1000 * 1000;
}

function cloudinaryClient() {
    const names = ["CLOUDINARY_CLOUD_NAME", "CLOUDINARY_API_KEY", "CLOUDINARY_API_SECRET"];
    if (names.some(name => !process.env[name]?.trim())) {
        throw new ApiError(503, "Object storage is not configured");
    }
    cloudinary.config({
        cloud_name: process.env.CLOUDINARY_CLOUD_NAME,
        api_key: process.env.CLOUDINARY_API_KEY,
        api_secret: process.env.CLOUDINARY_API_SECRET,
    });
    return cloudinary;
}

function r2Client() {
    const names = ["R2_ACCOUNT_ID", "R2_BUCKET_NAME", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY"];
    if (names.some(name => !process.env[name]?.trim())) {
        throw new ApiError(503, "R2 is not configured");
    }
    return {
        bucket: process.env.R2_BUCKET_NAME,
        client: new S3Client({
            region: "auto",
            endpoint: `https://${process.env.R2_ACCOUNT_ID}.r2.cloudflarestorage.com`,
            forcePathStyle: true,
            credentials: {
                accessKeyId: process.env.R2_ACCESS_KEY_ID,
                secretAccessKey: process.env.R2_SECRET_ACCESS_KEY,
            },
        }),
    };
}

// Cloudinary raw public IDs include an extension. Neither the original filename
// nor a MongoDB identifier is included in the public ID.
export const newStorageKey = (fileType, mimetype) => {
    const extension = fileType === "text" ? "txt"
        : fileType === "image" ? (mimetype === "image/png" ? "png" : "jpg")
        : fileType;
    return `ai-study-buddy/originals/${randomUUID()}.${extension}`;
};

export async function presignUpload(key, contentType, provider = currentProvider()) {
    if (provider === "r2") {
        const { client, bucket } = r2Client();
        return {
            method: "PUT",
            uploadUrl: await getSignedUrl(client, new PutObjectCommand({
                Bucket: bucket, Key: key, ContentType: contentType,
            }), { expiresIn: 1800 }),
            contentType,
        };
    }
    const client = cloudinaryClient();
    const params = {
        public_id: key,
        timestamp: Math.floor(Date.now() / 1000),
        type: "private",
        overwrite: "false",
    };
    return {
        method: "POST",
        uploadUrl: `https://api.cloudinary.com/v1_1/${encodeURIComponent(process.env.CLOUDINARY_CLOUD_NAME)}/raw/upload`,
        fields: {
            ...params,
            api_key: process.env.CLOUDINARY_API_KEY,
            signature: client.utils.api_sign_request(params, process.env.CLOUDINARY_API_SECRET),
        },
    };
}

export async function inspectOriginal(key, provider = currentProvider()) {
    if (provider === "r2") {
        const { client, bucket } = r2Client();
        const object = await client.send(new HeadObjectCommand({ Bucket: bucket, Key: key }));
        return { size: object.ContentLength, key, contentType: object.ContentType?.split(";")[0] };
    }
    const object = await cloudinaryClient().api.resource(key, { resource_type: "raw", type: "private" });
    return {
        size: object.bytes, key: object.public_id,
        resourceType: object.resource_type, deliveryType: object.type,
    };
}

export async function presignDownload(key, provider = currentProvider()) {
    if (provider === "r2") {
        const { client, bucket } = r2Client();
        return getSignedUrl(client, new GetObjectCommand({ Bucket: bucket, Key: key }), { expiresIn: 600 });
    }
    const format = key.split(".").pop();
    return cloudinaryClient().utils.private_download_url(key, format, {
        resource_type: "raw", type: "private",
        expires_at: Math.floor(Date.now() / 1000) + 600,
    });
}

export async function deleteOriginal(key, provider = currentProvider(), deliveryType = "private") {
    if (!key) return;
    if (provider === "r2") {
        const { client, bucket } = r2Client();
        await client.send(new DeleteObjectCommand({ Bucket: bucket, Key: key }));
        return;
    }
    const result = await cloudinaryClient().uploader.destroy(key, {
        resource_type: "raw", type: deliveryType, invalidate: true,
    });
    if (!["ok", "not found"].includes(result?.result)) {
        throw new Error("Cloudinary did not confirm deletion");
    }
}

// Kept as an object so controllers can replace methods in unit tests without
// configuring or contacting a cloud bucket.
export const objectStorage = {
    currentProvider, assertUploadsEnabled, maxUploadBytes, newStorageKey,
    presignUpload, inspectOriginal, presignDownload, deleteOriginal,
};
