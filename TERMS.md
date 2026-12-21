# Veil & Zymore Labs — Terms of Service and Telemetry Notice

**Effective Date:** December 21, 2026  
**Publisher:** Zymore Technologies (Jay Abhay Mehta)  
**Websites:** https://www.zymore.tech · https://labs.zymore.tech · https://callveil.zymore.tech  
**Contact:** support@zymore.tech

---

## 1. Acceptance of Terms
By downloading, installing, launching, or accessing **Veil** (`veil-desktop`), **CallVeil** (`callveil.zymore.tech`), or any associated software, documentation, updates, or web services provided by **Zymore Technologies** ("Zymore", "we", "us"), you agree to be bound by these Terms of Service ("Terms") and the accompanying [Zymore Source-Available Personal Non-Commercial License (v1.0)](LICENSE). If you do not agree to these Terms, do not install or use the Software.

## 2. Personal Non-Commercial License Scope
Veil is provided strictly for **personal, non-commercial, individual desktop use, research, and evaluation**. Commercial, enterprise, B2B, SaaS-resale, or white-label redistribution requires a separate written commercial license from Zymore Technologies (`support@zymore.tech`).

## 3. Desktop Automation, Voice & AI Disclaimers
- **User Responsibility for Actions:** Veil can inspect on-screen windows, synthesize mouse/keyboard input (`SendInput` / UI Automation), launch applications, and execute commands via attached CLI/LLM backends (`Codex CLI`, `Claude CLI`, `OpenCode CLI`, `Antigravity`, `Gemini`, `OpenAI`, `OpenRouter`, `Ollama`). You are solely responsible for reviewing and authorizing actions executed on your machine, especially when using **Turbo** or **Auto** permission modes.
- **No Warranty for AI Outputs:** AI-generated responses, speech transcriptions, translations, and automated actions may contain inaccuracies or unintended side effects. The Software is provided **"AS IS"** without warranties of any kind, express or implied.
- **Capture Exclusion Disclaimer:** While Veil applies Windows `WDA_EXCLUDEFROMCAPTURE` to supported overlay windows, we do not guarantee invisibility across all third-party drivers, OS builds, virtual displays, or external recording hardware.

## 4. Third-Party Services & Credentials
Veil integrates with third-party tools, MCP servers, GitHub plugins, and model providers using credentials or CLI sessions you supply locally. Your use of those third-party services is governed by their respective terms and privacy policies. Zymore Technologies does not collect or store your third-party API keys.

## 5. CallVeil Web Calling & Push Relay
When you enable **CallVeil** (`callveil.zymore.tech`), audio signaling and wake/approval notifications are relayed between your paired desktop and browser/PWA using your locally generated `device_id` and `call_secret`. Do not share your `device_id` or `call_secret` with untrusted parties.

## 6. Install & Usage Telemetry for Quality Improvement (Opt-Out Available)
To measure platform reliability, active adoption, version health, and overall software quality, **Veil collects minimal, anonymous install and usage telemetry by default**:
- **What we collect:** A randomly generated anonymous `install_id` (UUID stored locally in `%APPDATA%\Veil\config.json`), the Veil application version (e.g., `0.2.8`), operating system family/release (e.g., `Windows 11`), launch/heartbeat timestamps, and aggregate launch count.
- **What we do NOT collect:** We do **not** collect your name, email, keystrokes, screenshots, screen contents, voice recordings, transcripts, chat history, prompts, file paths, or API keys in telemetry payloads.
- **How to opt out:** You can opt out at any time by toggling off **"Send anonymous install & usage diagnostics"** in **Veil Settings → App Updates & Version**, or by setting `"telemetry_enabled": false` in `%APPDATA%\Veil\config.json`.

## 7. Limitation of Liability
To the maximum extent permitted by applicable law, Zymore Technologies and its founder/contributors shall not be liable for any indirect, incidental, special, consequential, or punitive damages, or any loss of data, profits, or system availability arising out of your use or inability to use the Software.

## 8. Changes to These Terms
We may update these Terms from time to time. Continued use of Veil or Zymore services after an update constitutes acceptance of the revised Terms.

## 9. Contact
Questions, commercial licensing inquiries, or privacy requests may be sent to **support@zymore.tech**.
