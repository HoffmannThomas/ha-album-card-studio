# Self-hosted Alexa playback: setup and migration

This guide covers Album Card Studio on Home Assistant, a standalone Music Assistant server, a self-hosted Alexa skill, a reverse proxy, and optional coexistence with Nextcloud AIO. It does not publish an Alexa skill, expose Home Assistant, or require your Amazon or music-provider credentials in Git. The private voice extensions described below are optional; the core NFC workflow does not depend on them.

## 1. Architecture

| Component | Role | Reachability |
|---|---|---|
| Home Assistant and Album Card Studio | Receives NFC scans, looks up card settings, selects content, and controls the configured player | Private LAN only |
| Music Assistant | Resolves media, maintains queues and serves audio to your players | Private LAN; only a deliberately limited stream path through the proxy if the Alexa integration needs a named HTTPS stream endpoint |
| Alexa skill service | Receives and authenticates signed Alexa requests | Internal container on a proxy network; only the configured HTTPS application endpoint exposed through the proxy |
| Reverse proxy (e.g. Nginx Proxy Manager) | Serves trusted TLS certificates and dispatches by hostname | Public HTTPS for explicitly intended sites and endpoints; admin UI private |
| LAN DNS (e.g. Pi-hole) | Resolves the stream hostname directly to the LAN proxy address when a local-only stream policy is used | Private LAN |
| Optional Nextcloud AIO | Shares public TLS proxy without sharing Home Assistant or Music Assistant administration | Own hostname; Talk may separately require TURN TCP/UDP |

Example hostnames: **skill.example.org** for Amazon's skill requests, **audio.example.org** for the stream URL, and **cloud.example.org** for Nextcloud. Replace them with names you control. The skill endpoint and the audio hostname are not interchangeable. Use separate virtual hosts so access rules for one cannot expose another.

## 2. Install in this order

1. **Home Assistant:** Install the supplied Home Assistant integration and configure NFC readers. Pair ESPHome or other readers through their normal integrations. Set the intended output and optionally a start volume per reader. Preserve the existing tag IDs if importing old cards.
2. **Music Assistant:** Deploy its official Docker Compose service (or a supported alternative). A standalone Docker deployment commonly uses Linux host networking for LAN discovery and audio. Mount its persistent data folder, enable the chosen media providers and HA integration, and verify that the intended media player appears in both apps. Keep the web API and native stream listener private.
3. **Alexa:** Deploy the chosen Music Assistant Alexa skill container using its upstream configuration. Pin a working image version or digest. Put the skill service on a shared Docker network with the proxy so the proxy can reach its container name and service port. Do not bind the backend directly on a public interface. Supply credentials and private settings via local environment or secret files, not a checked-in Compose file. Keep separate:
   - the Music Assistant connection and the public audio hostname used to construct stream URLs;
   - Amazon development / ASK credentials and skill identifiers;
   - the private companion webhook shared secret, only if using the optional voice extension.
4. **Proxy/DNS:** Point the public **skill** hostname at the proxy, obtain a certificate valid for it, and reverse-proxy the actual configured skill endpoint to the service on its private container network. Preserve the application's verification of Alexa's request signature, timestamp and expected skill ID; proxy TLS does not replace these checks. Do not route the skill host to HA or MA administration. Keep the proxy admin UI bound to localhost or a deliberately firewalled LAN interface.
5. **Audio:** Keep all Music Assistant paths blocked at **audio.example.org** except the specific flow endpoint needed by the integration, normally /flow/. For a deployment where local Echos fetch the audio, use split DNS so they resolve this name directly to the LAN proxy, still over trusted HTTPS. Restrict the flow endpoint to trusted client subnet(s) using the actual peer IP and exclude any router/hairpin source that would make outside requests appear local. Never trust arbitrary client-supplied forwarding headers. Preserve streaming (no proxy buffering and a practical read timeout). Confirm policy from both LAN and an outside connection. If Alexa's simulator or a device cannot reach a deliberately LAN-only stream, investigate routing/location before broadening access.
6. **Amazon Developer Console:** Use your existing custom skill and its actual HTTPS endpoint address, including any path. Keep the development locale and invocation name unless intentionally changing them. Add only the intended custom intents to your existing model, then build it and enable testing in Development. Do not deploy an example model over unrelated existing intents. Use the same Amazon account/skill at a new host if the endpoint, certificate and signature validation still work. Do not publish a private development skill to the Alexa store to make a local Echo test work.
7. **Optional Nextcloud AIO:** Keep Nextcloud on its own host name and configure the proxy using the AIO reverse-proxy guide. Use the AIO Apache upstream, not its management UI. Talk TURN is separate from the HTTPS proxy; if your deployment uses the bundled TURN server, preserve the configured TCP and UDP port (AIO's default is 3478). Verify the actual router/firewall rules and run an external Talk call before declaring the migration complete.

### Optional private voice extension

The additional spoken random-mix and random-podcast commands are separate from regular NFC/Alexa playback. If you have the companion extension installed, use its matching HA and skill packages and append its documented intent definitions to the development model. The HA webhook must be POST-only, reachable from the private skill backend but not the internet. Restore its shared secret separately. Pair each intended Echo to its own playback route; keep an unpaired Echo fail-closed. Restart or recreate only the changed component, and run migrations when no one is using the Echos. Test one Echo first.

## 3. What to back up and restore

| Component | Required for an equivalent move |
|---|---|
| Home Assistant | A restorable configuration/volume backup, including custom integrations, hidden storage, integrations/automations, entity/device registry, and registered NFC tags. Include ESPHome configuration and credentials if stored separately. |
| Album Card Studio | Reader → player mappings, optional per-reader start volumes, NFC registrations and, if already available, cached catalogues. A catalogue can be rebuilt; your NFC mappings are more important. For optional voice support, preserve the locally stored shared key and Echo bindings plus optional cached podcast lists. |
| Music Assistant | The server's full persistent data, Compose settings, provider configuration, server/HA credentials and chosen image version. Store user-specific account data in an encrypted backup. Take a consistent snapshot; don't copy a changing database without coordinating its backup. |
| Alexa skill | Existing Amazon account access; export the development language model, note the endpoint settings, and save the installed/pinned service and overlay versions. Store application secrets, ASK tokens/config, and the optional companion key in an encrypted secret backup. Do not write the live callback URL if it embeds a secret into a public runbook. |
| Reverse proxy | Proxy configuration, database/persistent data, certificate configuration and certificate keys. Keep TLS key material encrypted and restricted. Preserve custom route ACLs explicitly; restoring hosts alone may not restore their security policy if those rules live in separate configuration. |
| DNS/router | Registrar records, a LAN DNS export (including split-DNS records), and the list of **intended** port forwards and firewall rules. Include IPv6 checks where relevant. |
| Nextcloud AIO | Its own backup and restore plan, independent of HA/MA. Use the AIO backup/restore procedure and preserve Talk/RTC settings separately if moving it. |

**Only HA moves:** Restore HA and its registrations on the target. Update the HA target in the skill backend only if it uses the optional local webhook; update HA's internal links to MA if needed. If the public skill URL and TLS remain unchanged, the Amazon skill does not need to be recreated. Leave the existing audio hostname pointed at the existing stream proxy if MA did not move.

**Whole host moves:** Restore MA and HA; restore the skill backend; wire up the private proxy network; restore proxy configuration and TLS; verify each internal upstream before switching external DNS, router or LAN DNS. Reuse the same Amazon skill and endpoint if possible. Update DNS and the proxy's audio stream backend if the MA address changed. Preserve external Nextcloud/Talk routing independently. Keep the old stack offline and available as a fallback until the new one passes checks; do not let two home-automation or MA instances control the same devices concurrently.

## 4. Verify without playing audio first

1. HA and MA are reachable from the LAN; admin interfaces are not reachable from outside. Verify TLS using the expected hostname, not a bare-IP URL or an insecure certificate override.
2. Unsigned requests to the skill should not be accepted as Alexa requests. Check the build/test status for the existing Alexa development model. If the private companion offers a no-audio preview, test it with a synthetic/unpaired device and confirm that it cannot trigger playback.
3. Resolve the audio hostname on a LAN client and an outside client. A deliberately nonexistent flow path on the LAN may produce an upstream not-found response; an outside client must never reach the flow backend under a LAN-only policy. The root and other MA paths must not expose the app or API.
4. Check a preserved tag in Card Studio and confirm that the reader routes to the intended player. Test actual NFC playback and any Alexa voice commands only after the no-audio checks, on a chosen free device. If using Nextcloud, verify /status.php with valid TLS and test Talk externally where appropriate.

**Rollback:** Keep pre-change Compose files, data snapshots, DNS/router records and any previous Alexa development model. Reverse routing changes, stop the failed replacement instance and return to the last known working stack. If the replacement accepted writes, preserve those data separately before rollback. Never fix a failing stream by making all of Home Assistant or Music Assistant public.

## 5. What can be versioned in Git

Keep sanitized Compose templates, an example environment file with blank/placeholder values, readable intent definitions, locally written overlays, and this migration guide. Pin upstream revisions and link to their install instructions; do not import third-party code without checking its licence. Do not commit deployment secrets, actual network or account identifiers, Home Assistant backups, private webhook URLs, echo pairing state, TLS private keys, provider tokens, ASK profile data, or sensitive logs. Git is the reproducible starting point; your encrypted deployment backup supplies the environment-specific state.

## References

- [Home Assistant installation](https://www.home-assistant.io/installation/)
- [Music Assistant installation](https://www.music-assistant.io/installation/)
- [Nginx Proxy Manager](https://nginxproxymanager.com/guide/)
- [Host a custom Alexa skill over HTTPS](https://developer.amazon.com/en-US/docs/alexa/custom-skills/host-a-custom-skill-as-a-web-service.html)
- [Nextcloud AIO behind a reverse proxy](https://github.com/nextcloud/all-in-one/blob/main/reverse-proxy.md)
