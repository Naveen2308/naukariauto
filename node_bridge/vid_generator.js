/**
 * Naukri BotGuard vid token generator.
 *
 * This is a placeholder. To make it work:
 * 1. Download botguardSdk_v1.min.js from Naukri's CDN
 *    (inspect network tab during login on naukri.com)
 * 2. Place it in this directory as botguardSdk_v1.min.js
 * 3. The Python anti_bot.py will call this via subprocess
 *
 * Without the SDK file, login will proceed without the vid header
 * (may work but is less reliable).
 */

const fs = require('fs');
const path = require('path');

const sdkPath = path.join(__dirname, 'botguardSdk_v1.min.js');

if (!fs.existsSync(sdkPath)) {
    process.stderr.write('botguardSdk_v1.min.js not found. vid generation skipped.');
    process.exit(1);
}

// The actual generation is handled by anti_bot.py writing a temp JS file
// that loads the SDK. This file serves as documentation.
process.stderr.write('Use anti_bot.py to generate vid tokens.');
process.exit(1);
