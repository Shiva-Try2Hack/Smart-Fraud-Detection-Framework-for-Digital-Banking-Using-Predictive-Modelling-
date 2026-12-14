# Aegis Risk Engine Privacy and Device Telemetry Notice

## Purpose
Aegis Risk Engine collects minimal, non-invasive device and session telemetry during payment processing strictly to protect consumer accounts against financial fraud, account takeover, and automated scam vectors.

## Telemetry Fields & Privacy Guarantees
1. **Pseudorandom Device Identifier (`device_id`)**:
   - A randomly generated UUID created upon first application launch and persisted in app-private storage.
   - **Privacy Guarantee**: We **never** access or transmit permanent hardware identifiers (such as IMEI, MEID, IMSI, or MAC addresses).
2. **Untrusted Environment & Root / Emulator Checks (`is_rooted_or_emulator`)**:
   - Performs basic checks for root binaries (`/system/bin/su`) and standard QEMU emulator build tags.
   - **Production Note**: In commercial production environments, local heuristics are supplemented with the Google Play Integrity API for tamper-evident hardware-backed verdicts.
3. **Remote-Access & Screen-Sharing Inspection (`remote_access_app_detected`, `screen_sharing_active`)**:
   - Detects active display mirror / presentation sessions.
   - Inspects for specific known remote-support apps (e.g. AnyDesk, TeamViewer) declared strictly in the manifest `<queries>` element.
   - **Privacy Guarantee**: We **never** request `QUERY_ALL_PACKAGES` or inspect what other personal apps you have installed.
4. **Coarse Location (`coarse_location`)**:
   - City-level coarse location only (e.g. "Bengaluru"). Never accesses GPS fine coordinates or precise lat/long.
5. **Session Signals**:
   - Active session duration and authentication method (`BIOMETRIC`, `PIN`, `PASSWORD`) to prevent session hijacking.
