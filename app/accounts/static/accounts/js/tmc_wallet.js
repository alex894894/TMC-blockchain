
"use strict";

// ============================================================
// TMC WALLET
// Ed25519 + AES-256-GCM + DEK
// PBKDF2-SHA256 + HKDF-SHA256 Recovery Key
// ============================================================

const TMC_REGISTER_DOMAIN = new TextEncoder().encode(
    "TMC-REGISTER-V1\u0000"
);

const TMC_TRANSACTION_DOMAIN = new TextEncoder().encode(
    "TMC-TRANSACTION-V1\u0000"
);

const TMC_PBKDF2_ITERATIONS = 600000;
const TMC_WALLET_FORMAT = "TMC-WALLET-VAULT";
const TMC_BACKUP_FORMAT = "TMC-WALLET-BACKUP";

const TMC_DB_NAME = "TMCWalletDB";
const TMC_DB_VERSION = 2;


// ============================================================
// 1. Encoding helpers
// ============================================================

function toHex(bytes) {
    return Array.from(bytes)
        .map(b => b.toString(16).padStart(2, "0"))
        .join("");
}

function fromHex(value) {
    if (
        typeof value !== "string" ||
        value.length % 2 !== 0 ||
        !/^[0-9a-f]+$/i.test(value)
    ) {
        throw new Error("Invalid hexadecimal data.");
    }

    return Uint8Array.from(
        value.match(/.{2}/g),
        b => parseInt(b, 16)
    );
}

function toBase64(bytes) {
    let binary = "";

    for (const byte of bytes) {
        binary += String.fromCharCode(byte);
    }

    return btoa(binary);
}

function fromBase64(value) {
    if (typeof value !== "string") {
        throw new Error("Invalid Base64 data.");
    }

    let binary;

    try {
        binary = atob(value);
    } catch {
        throw new Error("Invalid Base64 data.");
    }

    return Uint8Array.from(
        binary,
        c => c.charCodeAt(0)
    );
}

function randomBytes(length) {
    return crypto.getRandomValues(new Uint8Array(length));
}

function validatePassword(password) {
    if (
        typeof password !== "string" ||
        password.length < 12
    ) {
        throw new Error(
            "Wallet password must contain at least 12 characters."
        );
    }
}


// ============================================================
// 2. Address and transaction helpers
// ============================================================

async function createTMCAddress(publicKeyBytes) {
    const hash = await crypto.subtle.digest(
        "SHA-256",
        publicKeyBytes
    );

    return "tmc_" + toHex(new Uint8Array(hash)).slice(0, 40);
}

function canonicalJSON(data) {
    const sorted = {};

    Object.keys(data)
        .sort()
        .forEach(key => {
            sorted[key] = data[key];
        });

    return JSON.stringify(sorted);
}

function registrationSigningBytes(transaction) {
    const json = new TextEncoder().encode(
        canonicalJSON(transaction)
    );

    const result = new Uint8Array(
        TMC_REGISTER_DOMAIN.length + json.length
    );

    result.set(TMC_REGISTER_DOMAIN);
    result.set(json, TMC_REGISTER_DOMAIN.length);

    return result;
}

function transferSigningBytes(transaction) {
    const fields = {
        type: transaction.type,
        sender: transaction.sender,
        recipient: transaction.recipient,
        amount_minor: transaction.amount_minor,
        nonce: transaction.nonce,
        public_key: transaction.public_key
    };

    const json = new TextEncoder().encode(
        canonicalJSON(fields)
    );

    const result = new Uint8Array(
        TMC_TRANSACTION_DOMAIN.length + json.length
    );

    result.set(TMC_TRANSACTION_DOMAIN);
    result.set(json, TMC_TRANSACTION_DOMAIN.length);

    return result;
}


async function signWalletTransfer(
    wallet,
    recipient,
    amountMinor,
    nonce
) {
    if (!wallet || !wallet.privateKey) {
        throw new Error("Wallet is not unlocked.");
    }

    if (
        typeof recipient !== "string" ||
        !/^tmc_[0-9a-f]{40}$/i.test(recipient)
    ) {
        throw new Error("Invalid recipient address.");
    }

    if (
        !Number.isSafeInteger(amountMinor) ||
        amountMinor <= 0
    ) {
        throw new Error("Invalid transfer amount.");
    }

    if (
        !Number.isSafeInteger(nonce) ||
        nonce <= 0
    ) {
        throw new Error("Invalid transaction nonce.");
    }

    const fields = {
        type: "transfer",
        sender: wallet.address,
        recipient: recipient.trim(),
        amount_minor: amountMinor,
        nonce: nonce,
        public_key: wallet.public_key
    };

    const signature = await crypto.subtle.sign(
        { name: "Ed25519" },
        wallet.privateKey,
        transferSigningBytes(fields)
    );

    return {
        ...fields,
        signature: toHex(new Uint8Array(signature))
    };
}




function walletAAD(purpose, address) {
    return new TextEncoder().encode(
        "TMC-WALLET-" +
        purpose +
        "-V2\u0000" +
        address +
        "\u00002"
    );
}


// ============================================================
// 3. Key derivation
// ============================================================

async function derivePasswordWrappingKey(password, salt) {
    const material = await crypto.subtle.importKey(
        "raw",
        new TextEncoder().encode(password),
        "PBKDF2",
        false,
        ["deriveKey"]
    );

    return crypto.subtle.deriveKey(
        {
            name: "PBKDF2",
            salt,
            iterations: TMC_PBKDF2_ITERATIONS,
            hash: "SHA-256"
        },
        material,
        {
            name: "AES-GCM",
            length: 256
        },
        false,
        ["encrypt", "decrypt"]
    );
}

async function deriveRecoveryWrappingKey(
    recoveryKeyBytes,
    salt,
    address
) {
    const material = await crypto.subtle.importKey(
        "raw",
        recoveryKeyBytes,
        "HKDF",
        false,
        ["deriveKey"]
    );

    const info = new TextEncoder().encode(
        "TMC-WALLET-RECOVERY-V2\u0000" + address
    );

    return crypto.subtle.deriveKey(
        {
            name: "HKDF",
            hash: "SHA-256",
            salt,
            info
        },
        material,
        {
            name: "AES-GCM",
            length: 256
        },
        false,
        ["encrypt", "decrypt"]
    );
}


// ============================================================
// 4. Keystore validation
// ============================================================

function validateKeystore(keystore) {
    if (
        !keystore ||
        keystore.format !== TMC_WALLET_FORMAT ||
        keystore.version !== 2 ||
        typeof keystore.address !== "string" ||
        !/^tmc_[0-9a-f]{40}$/i.test(keystore.address) ||
        typeof keystore.public_key !== "string" ||
        !/^[0-9a-f]{64}$/i.test(keystore.public_key)
    ) {
        throw new Error("Invalid wallet package.");
    }

    if (
        !keystore.encrypted_private_key ||
        !keystore.dek_wrappers
    ) {
        throw new Error("Incomplete wallet package.");
    }

    const encrypted = keystore.encrypted_private_key;

    if (
        encrypted.algorithm !== "AES-256-GCM" ||
        fromBase64(encrypted.iv).length !== 12 ||
        fromBase64(encrypted.ciphertext).length < 16
    ) {
        throw new Error("Invalid encrypted private key.");
    }

    const password = keystore.dek_wrappers.password;
    const recovery = keystore.dek_wrappers.recovery;

    if (
        !password ||
        password.algorithm !== "AES-256-GCM" ||
        password.kdf !== "PBKDF2-SHA256" ||
        password.iterations !== TMC_PBKDF2_ITERATIONS
    ) {
        throw new Error("Invalid password wrapper.");
    }

    if (
        !recovery ||
        recovery.algorithm !== "AES-256-GCM" ||
        recovery.kdf !== "HKDF-SHA256"
    ) {
        throw new Error("Invalid recovery wrapper.");
    }

    for (const wrapper of [password, recovery]) {
        if (
            fromBase64(wrapper.salt).length !== 16 ||
            fromBase64(wrapper.iv).length !== 12 ||
            fromBase64(wrapper.ciphertext).length !== 48
        ) {
            throw new Error("Invalid DEK wrapper.");
        }
    }

    return true;
}


// ============================================================
// 5. Create encrypted keystore
// ============================================================

async function createV2Keystore(
    privateKeyBytes,
    password,
    address,
    publicKeyHex
) {
    validatePassword(password);

    const dek = randomBytes(32);
    const recoveryBytes = randomBytes(32);

    try {
        const passwordSalt = randomBytes(16);
        const passwordIV = randomBytes(12);

        const recoverySalt = randomBytes(16);
        const recoveryIV = randomBytes(12);

        const privateIV = randomBytes(12);

        const dekKey = await crypto.subtle.importKey(
            "raw",
            dek,
            { name: "AES-GCM" },
            false,
            ["encrypt"]
        );

        const encryptedPrivateKey = await crypto.subtle.encrypt(
            {
                name: "AES-GCM",
                iv: privateIV,
                additionalData: walletAAD("PRIVATE-KEY", address)
            },
            dekKey,
            privateKeyBytes
        );

        const passwordKey = await derivePasswordWrappingKey(
            password,
            passwordSalt
        );

        const passwordCiphertext = await crypto.subtle.encrypt(
            {
                name: "AES-GCM",
                iv: passwordIV,
                additionalData: walletAAD("DEK-PASSWORD", address)
            },
            passwordKey,
            dek
        );

        const recoveryKey = toHex(recoveryBytes);

        const recoveryWrappingKey =
            await deriveRecoveryWrappingKey(
                recoveryBytes,
                recoverySalt,
                address
            );

        const recoveryCiphertext = await crypto.subtle.encrypt(
            {
                name: "AES-GCM",
                iv: recoveryIV,
                additionalData: walletAAD("DEK-RECOVERY", address)
            },
            recoveryWrappingKey,
            dek
        );

        const keystore = {
            format: TMC_WALLET_FORMAT,
            version: 2,
            address,
            public_key: publicKeyHex,

            encrypted_private_key: {
                algorithm: "AES-256-GCM",
                iv: toBase64(privateIV),
                ciphertext: toBase64(
                    new Uint8Array(encryptedPrivateKey)
                )
            },

            dek_wrappers: {
                password: {
                    algorithm: "AES-256-GCM",
                    kdf: "PBKDF2-SHA256",
                    iterations: TMC_PBKDF2_ITERATIONS,
                    salt: toBase64(passwordSalt),
                    iv: toBase64(passwordIV),
                    ciphertext: toBase64(
                        new Uint8Array(passwordCiphertext)
                    )
                },

                recovery: {
                    algorithm: "AES-256-GCM",
                    kdf: "HKDF-SHA256",
                    salt: toBase64(recoverySalt),
                    iv: toBase64(recoveryIV),
                    ciphertext: toBase64(
                        new Uint8Array(recoveryCiphertext)
                    )
                }
            }
        };

        validateKeystore(keystore);

        return {
            keystore,
            recoveryKey
        };
    } finally {
        dek.fill(0);
        recoveryBytes.fill(0);
    }
}


// ============================================================
// 6. Decrypt DEK
// ============================================================

async function decryptDEKWithPassword(keystore, password) {
    validatePassword(password);
    validateKeystore(keystore);

    const wrapper = keystore.dek_wrappers.password;

    const key = await derivePasswordWrappingKey(
        password,
        fromBase64(wrapper.salt)
    );

    try {
        const dek = new Uint8Array(
            await crypto.subtle.decrypt(
                {
                    name: "AES-GCM",
                    iv: fromBase64(wrapper.iv),
                    additionalData: walletAAD(
                        "DEK-PASSWORD",
                        keystore.address
                    )
                },
                key,
                fromBase64(wrapper.ciphertext)
            )
        );

        if (dek.length !== 32) {
            dek.fill(0);
            throw new Error("Invalid DEK.");
        }

        return dek;
    } catch {
        throw new Error("Incorrect wallet password.");
    }
}

async function decryptDEKWithRecovery(
    keystore,
    recoveryKeyHex
) {
    validateKeystore(keystore);

    if (
        typeof recoveryKeyHex !== "string" ||
        !/^[0-9a-f]{64}$/i.test(recoveryKeyHex)
    ) {
        throw new Error("Recovery Key must contain 64 hexadecimal characters.");
    }

    const recoveryBytes = fromHex(recoveryKeyHex);

    try {
        const wrapper = keystore.dek_wrappers.recovery;

        const key = await deriveRecoveryWrappingKey(
            recoveryBytes,
            fromBase64(wrapper.salt),
            keystore.address
        );

        try {
            const dek = new Uint8Array(
                await crypto.subtle.decrypt(
                    {
                        name: "AES-GCM",
                        iv: fromBase64(wrapper.iv),
                        additionalData: walletAAD(
                            "DEK-RECOVERY",
                            keystore.address
                        )
                    },
                    key,
                    fromBase64(wrapper.ciphertext)
                )
            );

            if (dek.length !== 32) {
                dek.fill(0);
                throw new Error("Invalid DEK.");
            }

            return dek;
        } catch {
            throw new Error("Incorrect Recovery Key.");
        }
    } finally {
        recoveryBytes.fill(0);
    }
}


// ============================================================
// 7. Decrypt private key
// ============================================================

async function decryptPrivateKeyWithDEK(keystore, dek) {
    const encrypted = keystore.encrypted_private_key;

    const key = await crypto.subtle.importKey(
        "raw",
        dek,
        { name: "AES-GCM" },
        false,
        ["decrypt"]
    );

    return new Uint8Array(
        await crypto.subtle.decrypt(
            {
                name: "AES-GCM",
                iv: fromBase64(encrypted.iv),
                additionalData: walletAAD(
                    "PRIVATE-KEY",
                    keystore.address
                )
            },
            key,
            fromBase64(encrypted.ciphertext)
        )
    );
}

async function decryptV2PrivateKey(keystore, password) {
    const dek = await decryptDEKWithPassword(
        keystore,
        password
    );

    try {
        return await decryptPrivateKeyWithDEK(keystore, dek);
    } finally {
        dek.fill(0);
    }
}

async function decryptV2PrivateKeyWithRecovery(
    keystore,
    recoveryKey
) {
    const dek = await decryptDEKWithRecovery(
        keystore,
        recoveryKey
    );

    try {
        return await decryptPrivateKeyWithDEK(keystore, dek);
    } finally {
        dek.fill(0);
    }
}


// ============================================================
// 8. IndexedDB
// ============================================================

function openTMCWalletDB() {
    return new Promise((resolve, reject) => {
        const request = indexedDB.open(
            TMC_DB_NAME,
            TMC_DB_VERSION
        );

        request.onupgradeneeded = () => {
            const db = request.result;

            if (!db.objectStoreNames.contains("wallets")) {
                db.createObjectStore("wallets", {
                    keyPath: "address"
                });
            }
        };

        request.onsuccess = () => resolve(request.result);
        request.onerror = () => reject(request.error);
    });
}

async function getEncryptedWallet(address) {
    const db = await openTMCWalletDB();

    return new Promise((resolve, reject) => {
        const tx = db.transaction("wallets", "readonly");
        const request = tx.objectStore("wallets").get(address);

        request.onsuccess = () => resolve(request.result || null);
        request.onerror = () => reject(request.error);

        tx.oncomplete = () => db.close();
        tx.onerror = () => db.close();
        tx.onabort = () => db.close();
    });
}

async function getWalletWithServerFallback(address) {
    // 1. Сначала проверяем локальный IndexedDB.
    let wallet = await getEncryptedWallet(address);

    if (wallet) {
        return wallet;
    }

    // 2. Если локальной копии нет, запрашиваем её у Django.
    const response = await fetch("/wallet/api/keystore/", {
        method: "GET",
        credentials: "same-origin",
        headers: {
            "Accept": "application/json"
        }
    });

    let data;

    try {
        data = await response.json();
    } catch {
        throw new Error("Server returned an invalid response.");
    }

    if (!response.ok) {
        throw new Error(
            data.error || "Could not retrieve wallet from server."
        );
    }

    const keystore = data.keystore;

    // 3. Проверяем полученный Keystore.
    validateKeystore(keystore);

    if (keystore.address !== address) {
        throw new Error("Server wallet address mismatch.");
    }

    // 4. Сохраняем зашифрованную копию в IndexedDB.
    const walletRecord = {
        address: keystore.address,
        public_key: keystore.public_key,
        keystore: keystore
    };

    await saveEncryptedWallet(walletRecord);

    return walletRecord;
}


async function saveEncryptedWallet(wallet) {
    const db = await openTMCWalletDB();

    return new Promise((resolve, reject) => {
        const tx = db.transaction("wallets", "readwrite");

        tx.objectStore("wallets").add(wallet);

        tx.oncomplete = () => {
            db.close();
            resolve(true);
        };

        tx.onerror = () => {
            db.close();
            reject(tx.error);
        };

        tx.onabort = () => {
            db.close();
            reject(tx.error);
        };
    });
}

async function saveImportedWallet(wallet) {
    return saveEncryptedWallet(wallet);
}


// ============================================================
// 9. Verify Ed25519 key pair
// ============================================================

async function verifyWalletKeyPair(
    address,
    publicKeyHex,
    privateKeyBytes
) {
    const publicKeyBytes = fromHex(publicKeyHex);

    if (publicKeyBytes.length !== 32) {
        throw new Error("Invalid Ed25519 public key.");
    }

    const expectedAddress = await createTMCAddress(
        publicKeyBytes
    );

    if (expectedAddress !== address) {
        throw new Error("Wallet address does not match public key.");
    }

    const privateKey = await crypto.subtle.importKey(
        "pkcs8",
        privateKeyBytes,
        { name: "Ed25519" },
        false,
        ["sign"]
    );

    const publicKey = await crypto.subtle.importKey(
        "raw",
        publicKeyBytes,
        { name: "Ed25519" },
        false,
        ["verify"]
    );

    const challenge = new TextEncoder().encode(
        "TMC-WALLET-KEY-CHECK-V1"
    );

    const signature = await crypto.subtle.sign(
        { name: "Ed25519" },
        privateKey,
        challenge
    );

    const valid = await crypto.subtle.verify(
        { name: "Ed25519" },
        publicKey,
        signature,
        challenge
    );

    if (!valid) {
        throw new Error("Wallet key verification failed.");
    }

    return privateKey;
}


// ============================================================
// 10. Two-stage wallet creation
// ============================================================

// Stage 1:
// Generate wallet in memory. Do NOT save to IndexedDB yet.
// The Recovery Key is returned only to the current page.

async function createTMCWallet(password) {
    validatePassword(password);

    const keyPair = await crypto.subtle.generateKey(
        { name: "Ed25519" },
        true,
        ["sign", "verify"]
    );

    const publicKeyBytes = new Uint8Array(
        await crypto.subtle.exportKey("raw", keyPair.publicKey)
    );

    const privateKeyBytes = new Uint8Array(
        await crypto.subtle.exportKey("pkcs8", keyPair.privateKey)
    );

    try {
        const publicKeyHex = toHex(publicKeyBytes);
        const address = await createTMCAddress(publicKeyBytes);

        if (await getEncryptedWallet(address)) {
            throw new Error("Wallet already exists in this browser.");
        }

        const fields = {
            type: "register_account",
            address,
            public_key: publicKeyHex
        };

        const signature = await crypto.subtle.sign(
            { name: "Ed25519" },
            keyPair.privateKey,
            registrationSigningBytes(fields)
        );

        const transaction = {
            ...fields,
            signature: toHex(new Uint8Array(signature))
        };

        const encrypted = await createV2Keystore(
            privateKeyBytes,
            password,
            address,
            publicKeyHex
        );

        // This object exists only in page memory until confirmation.
        return {
            address,
            public_key: publicKeyHex,
            keystore: encrypted.keystore,
            transaction,
            recoveryKey: encrypted.recoveryKey,
            confirmed: false
        };
    } finally {
        privateKeyBytes.fill(0);
    }
}


// Stage 2:
// Call only after the user confirms that the Recovery Key is saved.

async function confirmAndSaveCreatedWallet(createdWallet) {
    if (
        !createdWallet ||
        createdWallet.confirmed !== false ||
        !createdWallet.address ||
        !createdWallet.public_key ||
        !createdWallet.keystore
    ) {
        throw new Error("Invalid pending wallet.");
    }

    validateKeystore(createdWallet.keystore);

    if (
        createdWallet.keystore.address !== createdWallet.address ||
        createdWallet.keystore.public_key !== createdWallet.public_key
    ) {
        throw new Error("Wallet package mismatch.");
    }

    const existing = await getEncryptedWallet(
        createdWallet.address
    );

    if (existing) {
        throw new Error("Wallet already exists in this browser.");
    }

    const walletRecord = {
        address: createdWallet.address,
        public_key: createdWallet.public_key,
        keystore: createdWallet.keystore
    };

    await saveEncryptedWallet(walletRecord);

    // Do not persist the Recovery Key.
    createdWallet.confirmed = true;
    createdWallet.recoveryKey = null;

    return {
        address: walletRecord.address,
        public_key: walletRecord.public_key
    };
}


// ============================================================
// 11. Unlock wallet
// ============================================================

async function unlockTMCWallet(address, password) {
    const wallet = await getWalletWithServerFallback(address);

    if (!wallet) {
        throw new Error("Wallet not found in this browser.");
    }

    if (
        wallet.address !== address ||
        !wallet.keystore ||
        wallet.keystore.address !== address ||
        wallet.keystore.public_key !== wallet.public_key
    ) {
        throw new Error("Wallet data mismatch.");
    }

    const privateKeyBytes = await decryptV2PrivateKey(
        wallet.keystore,
        password
    );

    try {
        const privateKey = await verifyWalletKeyPair(
            wallet.address,
            wallet.public_key,
            privateKeyBytes
        );

        return {
            address: wallet.address,
            public_key: wallet.public_key,
            privateKey
        };
    } finally {
        privateKeyBytes.fill(0);
    }
}

async function unlockTMCWalletWithRecovery(
    address,
    recoveryKey
) {
    const wallet = await getWalletWithServerFallback(address);

    if (!wallet) {
        throw new Error("Wallet not found in this browser.");
    }

    const privateKeyBytes =
        await decryptV2PrivateKeyWithRecovery(
            wallet.keystore,
            recoveryKey
        );

    try {
        const privateKey = await verifyWalletKeyPair(
            wallet.address,
            wallet.public_key,
            privateKeyBytes
        );

        return {
            address: wallet.address,
            public_key: wallet.public_key,
            privateKey
        };
    } finally {
        privateKeyBytes.fill(0);
    }
}


// ============================================================
// 12. Registration signing
// ============================================================

async function signWalletRegistration(wallet) {
    const fields = {
        type: "register_account",
        address: wallet.address,
        public_key: wallet.public_key
    };

    const signature = await crypto.subtle.sign(
        { name: "Ed25519" },
        wallet.privateKey,
        registrationSigningBytes(fields)
    );

    return {
        ...fields,
        signature: toHex(new Uint8Array(signature))
    };
}


// ============================================================
// 13. Backup export
// ============================================================

async function exportTMCWallet(address) {
    const wallet = await getEncryptedWallet(address);

    if (!wallet) {
        throw new Error("Wallet not found.");
    }

    validateKeystore(wallet.keystore);

    const backup = {
        format: TMC_BACKUP_FORMAT,
        version: 2,
        exported_at: new Date().toISOString(),
        wallet
    };

    const blob = new Blob(
        [JSON.stringify(backup, null, 2)],
        { type: "application/json" }
    );

    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");

    link.href = url;
    link.download = address + ".tmcwallet";

    document.body.appendChild(link);
    link.click();
    link.remove();

    setTimeout(() => URL.revokeObjectURL(url), 1000);

    return true;
}


// ============================================================
// 14. Backup import
// ============================================================

async function readTMCWalletBackup(file) {
    if (
        !file ||
        typeof file.name !== "string" ||
        !file.name.toLowerCase().endsWith(".tmcwallet")
    ) {
        throw new Error("Select a valid .tmcwallet file.");
    }

    if (file.size > 100000) {
        throw new Error("Wallet backup file is too large.");
    }

    let backup;

    try {
        backup = JSON.parse(await file.text());
    } catch {
        throw new Error("Invalid wallet backup file.");
    }

    if (
        backup.format !== TMC_BACKUP_FORMAT ||
        backup.version !== 2 ||
        !backup.wallet
    ) {
        throw new Error("Unsupported wallet backup format.");
    }

    const wallet = backup.wallet;

    validateKeystore(wallet.keystore);

    if (
        wallet.address !== wallet.keystore.address ||
        wallet.public_key !== wallet.keystore.public_key
    ) {
        throw new Error("Wallet backup data mismatch.");
    }

    return wallet;
}

async function unlockWalletFromBackup(wallet, password) {
    const privateKeyBytes = await decryptV2PrivateKey(
        wallet.keystore,
        password
    );

    try {
        const privateKey = await verifyWalletKeyPair(
            wallet.address,
            wallet.public_key,
            privateKeyBytes
        );

        return {
            address: wallet.address,
            public_key: wallet.public_key,
            privateKey
        };
    } finally {
        privateKeyBytes.fill(0);
    }
}

async function unlockWalletFromBackupWithRecovery(
    wallet,
    recoveryKey
) {
    const privateKeyBytes =
        await decryptV2PrivateKeyWithRecovery(
            wallet.keystore,
            recoveryKey
        );

    try {
        const privateKey = await verifyWalletKeyPair(
            wallet.address,
            wallet.public_key,
            privateKeyBytes
        );

        return {
            address: wallet.address,
            public_key: wallet.public_key,
            privateKey
        };
    } finally {
        privateKeyBytes.fill(0);
    }
}

async function importTMCWallet(file, password) {
    const wallet = await readTMCWalletBackup(file);

    // Verify password and private/public key pair before saving.
    await unlockWalletFromBackup(wallet, password);

    if (await getEncryptedWallet(wallet.address)) {
        throw new Error("This wallet already exists in this browser.");
    }

    await saveImportedWallet({
        address: wallet.address,
        public_key: wallet.public_key,
        keystore: wallet.keystore
    });

    return {
        address: wallet.address,
        public_key: wallet.public_key
    };
}

async function importTMCWalletWithRecovery(file, recoveryKey) {
    const wallet = await readTMCWalletBackup(file);

    await unlockWalletFromBackupWithRecovery(
        wallet,
        recoveryKey
    );

    if (await getEncryptedWallet(wallet.address)) {
        throw new Error("This wallet already exists in this browser.");
    }

    await saveImportedWallet({
        address: wallet.address,
        public_key: wallet.public_key,
        keystore: wallet.keystore
    });

    return {
        address: wallet.address,
        public_key: wallet.public_key
    };
}


// ============================================================
// 15. Compatibility and restore tests
// ============================================================

async function testTMCWalletCompatibility() {
    const keyPair = await crypto.subtle.generateKey(
        { name: "Ed25519" },
        true,
        ["sign", "verify"]
    );

    const publicKey = new Uint8Array(
        await crypto.subtle.exportKey("raw", keyPair.publicKey)
    );

    const address = await createTMCAddress(publicKey);

    const fields = {
        type: "register_account",
        address,
        public_key: toHex(publicKey)
    };

    const signature = await crypto.subtle.sign(
        { name: "Ed25519" },
        keyPair.privateKey,
        registrationSigningBytes(fields)
    );

    return {
        ...fields,
        signature: toHex(new Uint8Array(signature))
    };
}

async function testTMCWalletRestore(address, password) {
    const wallet = await unlockTMCWallet(address, password);

    return {
        success: true,
        address: wallet.address,
        public_key: wallet.public_key
    };
}

// ============================================================
// 16. Wallet creation page handlers
// ============================================================

document.addEventListener("DOMContentLoaded", () => {
    const createButton = document.getElementById(
        "create-wallet-button"
    );

    // Bu sahypada gapjyk döretmek bölümi ýok bolsa, çyk.
    if (!createButton) {
        return;
    }

    const passwordInput = document.getElementById(
        "create-wallet-password"
    );

    const confirmPasswordInput = document.getElementById(
        "confirm-wallet-password"
    );

    const createStatus = document.getElementById(
        "create-wallet-status"
    );

    const recoverySection = document.getElementById(
        "recovery-confirmation-section"
    );

    const recoveryDisplay = document.getElementById(
        "created-recovery-key"
    );

    const addressDisplay = document.getElementById(
        "created-wallet-address"
    );

    const copyRecoveryButton = document.getElementById(
        "copy-recovery-key-button"
    );

    const recoveryInput = document.getElementById(
        "confirm-recovery-key"
    );

    const recoverySavedCheckbox = document.getElementById(
        "recovery-key-saved"
    );

    const confirmCreationButton = document.getElementById(
        "confirm-wallet-creation-button"
    );

    const submitForm = document.getElementById(
        "wallet-creation-submit-form"
    );

    const addressField = document.getElementById(
        "created-wallet-address-input"
    );

    const publicKeyField = document.getElementById(
        "created-wallet-public-key-input"
    );

    const transactionField = document.getElementById(
        "created-wallet-transaction-input"
    );

    const keystoreField = document.getElementById(
        "created-wallet-keystore-input"
    );

    let pendingWallet = null;

    // --------------------------------------------------------
    // Stage 1: Create wallet
    // --------------------------------------------------------

    createButton.addEventListener("click", async () => {
        if (pendingWallet) {
            return;
        }

        const password = passwordInput.value;
        const confirmPassword = confirmPasswordInput.value;

        if (password !== confirmPassword) {
            createStatus.textContent =
                "Girizilen parollar biri-birine gabat gelenok.";
            return;
        }

        if (password.length < 12) {
            createStatus.textContent =
                "Gapjyk paroly azyndan 12 simwoldan ybarat bolmaly.";
            return;
        }

        createButton.disabled = true;
        createStatus.textContent =
            "TMC gapjygy döredilýär. Garaşyň...";

        try {
            pendingWallet = await createTMCWallet(password);

            passwordInput.value = "";
            confirmPasswordInput.value = "";

            addressDisplay.textContent =
                "Gapjyk salgysy: " + pendingWallet.address;

            recoveryDisplay.textContent =
                pendingWallet.recoveryKey;

            recoveryInput.value = "";
            recoverySavedCheckbox.checked = false;
            confirmCreationButton.disabled = true;

            recoverySection.hidden = false;

            createStatus.textContent =
                "Gapjyk döredildi. Recovery Key-i howpsuz ýerde saklaň.";

            recoverySection.scrollIntoView({
                behavior: "smooth",
                block: "start"
            });

        } catch (error) {
            pendingWallet = null;

            createStatus.textContent =
                "Ýalňyşlyk: " + error.message;

            createButton.disabled = false;
        }
    });

    // --------------------------------------------------------
    // Copy Recovery Key
    // --------------------------------------------------------

    copyRecoveryButton.addEventListener("click", async () => {
        if (!pendingWallet || !pendingWallet.recoveryKey) {
            return;
        }

        try {
            await navigator.clipboard.writeText(
                pendingWallet.recoveryKey
            );

            createStatus.textContent =
                "Recovery Key göçürildi. Ony howpsuz ýerde saklaň.";

        } catch (error) {
            createStatus.textContent =
                "Awtomatiki göçürmek başartmady. Recovery Key-i el bilen göçüriň.";
        }
    });

    // --------------------------------------------------------
    // Stage 2: Check Recovery Key confirmation
    // --------------------------------------------------------

    function updateConfirmationButton() {
        if (!pendingWallet) {
            confirmCreationButton.disabled = true;
            return;
        }

        const enteredKey = recoveryInput.value.trim();

        const keyMatches =
            enteredKey.toLowerCase() ===
            pendingWallet.recoveryKey.toLowerCase();

        confirmCreationButton.disabled = !(
            keyMatches &&
            recoverySavedCheckbox.checked
        );
    }

    recoveryInput.addEventListener(
        "input",
        updateConfirmationButton
    );

    recoverySavedCheckbox.addEventListener(
        "change",
        updateConfirmationButton
    );

    // --------------------------------------------------------
    // Stage 3: Save locally and submit to Django
    // --------------------------------------------------------

    confirmCreationButton.addEventListener(
        "click",
        async () => {
            if (
                !pendingWallet ||
                !recoverySavedCheckbox.checked ||
                recoveryInput.value.trim().toLowerCase() !==
                    pendingWallet.recoveryKey.toLowerCase()
            ) {
                createStatus.textContent =
                    "Recovery Key-i dogry giriziň we onuň saklanandygyny tassyklaň.";
                return;
            }

            confirmCreationButton.disabled = true;
            createStatus.textContent =
                "Gapjyk howpsuz saklanýar...";

            try {
                // Save encrypted Keystore in browser IndexedDB.
                const savedWallet =
                    await confirmAndSaveCreatedWallet(
                        pendingWallet
                    );

                // Prepare the POST request to Django.
                addressField.value = savedWallet.address;
                publicKeyField.value = savedWallet.public_key;

                transactionField.value = JSON.stringify(
                    pendingWallet.transaction
                );

                keystoreField.value = JSON.stringify(
                    pendingWallet.keystore
                );

                // Remove Recovery Key from page and pending object.
                recoveryDisplay.textContent = "";
                recoveryInput.value = "";

                pendingWallet = null;

                createStatus.textContent =
                    "Gapjyk saklandy. Blockchain toruna birikdirilýär...";

                // Submit signed registration transaction.
                submitForm.submit();

            } catch (error) {
                createStatus.textContent =
                    "Ýalňyşlyk: " + error.message;

                confirmCreationButton.disabled = false;
            }
        }
    );
});