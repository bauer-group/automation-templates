# Secrets Reference

Diese Dokumentation listet alle Secrets auf, die von den Workflows in diesem Repository verwendet werden.

## Quick Setup

Für die meisten Projekte werden folgende **Organization Secrets** benötigt:

| Secret | Erforderlich | Beschreibung |
|--------|--------------|--------------|
| `CODECOV_TOKEN` | Empfohlen | Global Upload Token für Code Coverage |
| `DOCKER_USERNAME` | Optional | Docker Hub Benutzername |
| `DOCKER_PASSWORD` | Optional | Docker Hub Passwort/Token |
| `GITLEAKS_LICENSE` | Optional | Gitleaks License (kostenlos), nur wenn Gitleaks eingeschaltet ist (opt-in) |
| `NUGET_API_KEY` | Optional | NuGet.org API Key (Publishing) - seit 2026 höchstens 30 Tage gültig, Trusted Publishing bevorzugen |
| `NUGET_USER` | Optional | nuget.org-Profilname des Users, der die Trusted-Publishing-Policy angelegt hat (nicht die Organisation, nicht die E-Mail) - für `.github/actions/nuget-trusted-publish` |
| `DOTNET_NUGET_RESTORE_CREDENTIALS` | Optional | PAT (`read:packages`) für Restore aus privaten NuGet-Feeds |
| `PYPI_API_TOKEN` | Optional | PyPI Publishing Token |
| `PAT_READWRITE_ORGANISATION` | Optional | PAT für Fork-Sync, Auto-Wartung und Base-Image-Monitor (triggert Folge-Workflows, schreibt Digest-Variablen) |

## Secrets nach Kategorie

### Automatisch verfügbar

| Secret | Beschreibung |
|--------|--------------|
| `GITHUB_TOKEN` | Automatisch von GitHub bereitgestellt. Berechtigt für das aktuelle Repository. |

> **Container-Pakete mit `internal`-Sichtbarkeit:** Der `GITHUB_TOKEN` genügt auch organisationsübergreifend innerhalb derselben Enterprise — **kein** PAT nötig. Der **aufrufende** Workflow muss dafür aber `packages: read` gewähren. Achtung: Ein *partieller* `permissions:`-Block, der `packages` nicht nennt, setzt den Scope auf `none` und bricht den Pull; ein *fehlender* Block nicht. Details: [GHCR Internal Visibility](./ghcr-internal-visibility.md).

### Code Coverage

| Secret | Workflows | Beschreibung | Einrichtung |
|--------|-----------|--------------|-------------|
| `CODECOV_TOKEN` | dotnet-build, nodejs-build, python-build | Upload Token für Codecov | [codecov.io](https://codecov.io) → Organization Settings → Global Upload Token |

> **Tipp:** Verwende den **Global Upload Token** auf Organization-Ebene, damit der gleiche Token für alle Repositories funktioniert.

### Firmware-Signierung

| Secret | Workflows | Beschreibung | Einrichtung |
|--------|-----------|--------------|-------------|
| `FIRMWARE_SIGNING_KEY_PEM` | esp32-build, zephyr-build | Privater Schlüssel im PEM-Format, mit dem Release-Builds signiert werden. Nur nötig, wenn der Input `signing-public-key` gesetzt ist. ESP32: RSA-3072, ECDSA P-256 oder P-384, passend zur `sdkconfig`. Zephyr: ECDSA P-256 | `openssl genpkey -algorithm EC -pkeyopt ec_paramgen_curve:P-256 -out key.pem` (RSA: `-algorithm RSA -pkeyopt rsa_keygen_bits:3072`). Den öffentlichen Teil einchecken: `openssl pkey -in key.pem -pubout -out key.pub.pem` |

> **Ein verlorener Schlüssel lässt sich nicht ersetzen:** Geräte im Feld nehmen danach keine Updates mehr an. Den Schlüssel offline sichern, bevor das erste Gerät ausgeliefert wird, und je Produktlinie einen eigenen verwenden.
>
> **Schutz über ein Environment:** Mit dem Input `signing-environment` läuft nur der Signier-Job in diesem GitHub-Environment; dort gelten Freigaben und eigene Secrets. Das Environment **vor** dem ersten Lauf anlegen und schützen, denn GitHub legt ein fehlendes ohne jeden Schutz an. Der aufrufende Job muss das Secret trotzdem unter `secrets:` übergeben, sonst ist es im Template leer ([GitHub-Dokumentation](https://docs.github.com/en/actions/how-tos/reuse-automations/reuse-workflows#using-inputs-and-secrets-in-a-reusable-workflow)). Das Template meldet dann: `The secret FIRMWARE_SIGNING_KEY_PEM is empty. The calling job must pass it under secrets:, even if it is stored in the environment. If it does, check the name of the secret and signing-environment.` Eine Beschränkung des Environments nur auf Tags schützt den Schlüssel nicht: Wer Schreibrechte hat, kann mit einem geänderten Workflow einen passenden Tag pushen. Deshalb zusätzlich per Regel festlegen, wer die Tags `v*` anlegen darf, oder eine Freigabe durch eine Person im Environment verlangen. Der Schlüssel ist nur in dem einen Schritt sichtbar, der signiert, und nie in Pull Requests.
>
> **Mehrere Schlüssel in einem Repository:** zuordnen mit `FIRMWARE_SIGNING_KEY_PEM: ${{ secrets.GATEWAY_SIGNING_KEY_PEM }}`. Das geht mit Secrets des Repositorys oder der Organisation. In einem Environment muss das Secret `FIRMWARE_SIGNING_KEY_PEM` heißen; mehrere Schlüssel brauchen dort je ein eigenes Environment.
>
> **Schritt für Schritt:** [ESP32](workflows/esp32-build.md#signing), [Zephyr](workflows/zephyr-build.md#signing).

### Code Quality (SonarQube)

| Secret | Workflows | Beschreibung | Einrichtung |
|--------|-----------|--------------|-------------|
| `SONARQUBE_TOKEN` | dotnet-build, nodejs-build, python-build, php-build, modules-code-quality | API Token für den self-hosted SonarQube Server | SonarQube → My Account → Security → Token generieren |
| `SONARQUBE_HOST_URL` | dotnet-build, nodejs-build, python-build, php-build, modules-code-quality | URL des self-hosted SonarQube Servers (z.B. `https://sonar.bauer-group.com`) | Eure Server-Adresse |

> Beide sind **optional** und als **Organization Secrets** hinterlegt. Aktivierung pro Build über den Input `enable-sonar: true`; fehlen Token/URL, gibt der Job nur eine **Warnung** aus statt zu scheitern.
>
> Für **SonarQube Cloud** (`sonar-edition: cloud`) wird nur `SONARQUBE_TOKEN` (ein Cloud-Token) plus die Organization benötigt — `SONARQUBE_HOST_URL` wird dann ignoriert.

### Docker & Container

| Secret | Workflows | Beschreibung | Einrichtung |
|--------|-----------|--------------|-------------|
| `DOCKER_USERNAME` | docker-build (bei `publish-to: ghcr` optional), dotnet-build, nodejs-build, backup-roundtrip (optional) | Docker Hub Benutzername | [hub.docker.com](https://hub.docker.com) Account Settings |
| `DOCKER_PASSWORD` | docker-build (bei `publish-to: ghcr` optional), dotnet-build, nodejs-build, backup-roundtrip (optional) | Docker Hub Access Token | Docker Hub → Account Settings → Security → Access Tokens |
| `COSIGN_PRIVATE_KEY` | docker-build | Sigstore Cosign Private Key | `cosign generate-key-pair` |
| `COSIGN_PASSWORD` | docker-build | Passwort für Cosign Key | Selbst festlegen |

> **Fork Docker Build** (`fork-docker-build.yml`) benötigt **kein** konfiguriertes Secret — der GHCR-Login läuft über den automatischen `GITHUB_TOKEN`.

> **Docker Build mit `publish-to: ghcr`** (`docker-build.yml`, Standard) benötigt `DOCKER_USERNAME` / `DOCKER_PASSWORD` **nicht**. Mit `secrets: inherit` übergeben, meldet sich der Build vor dem ersten Pull bei Docker Hub an: Base-Images sowie das BuildKit- und QEMU-Image werden dann unter dem Kontingent des Kontos statt anonym gezogen, und parallele Builds laufen nicht mehr in Docker Hubs Pull-Limit pro Runner-IP (`429 toomanyrequests`). Ein Access Token mit Leserechten genügt dafür. Ohne die Secrets (Forks, Dependabot-Läufe, Caller ohne `secrets: inherit`) wird anonym gezogen wie bisher; ein fehlgeschlagener Login erzeugt nur eine Warnung. Bei `publish-to: dockerhub` / `both` bleiben beide Secrets Pflicht (dort mit Schreibrechten). Siehe [Docker Build → Docker Hub Pull Login](./workflows/docker-build.md#docker-hub-pull-login).

> **Backup Round-Trip Test** (`modules-backup-roundtrip-test.yml`) benötigt **kein** Secret. `DOCKER_USERNAME` / `DOCKER_PASSWORD` sind optional: Mit `secrets: inherit` übergeben, zieht das Modul von Docker Hub angemeldet statt anonym und läuft nicht in Docker Hubs Pull-Limit pro Runner-IP (`429 toomanyrequests`). Der GHCR-Login nutzt den automatischen `GITHUB_TOKEN` (der aufrufende Job muss `packages: read` gewähren), und jedes Passwort, das der Stack braucht, wird pro Lauf über `generated-secrets` erzeugt und maskiert — ebenso die Zugangsdaten des Wegwerf-S3-Servers (`s3-destination`). Produktions-Credentials gehören weder in `env-overrides` noch ins Repository — Quellen, die ein externes Konto brauchen, werden für den Test abgeschaltet. Siehe [Backup Round-Trip Test → Secrets](./workflows/modules-backup-roundtrip-test.md#secrets).

> **GitHub Packages im Docker-Build** (`docker-build.yml`) braucht **keinen** PAT: `github-token-secret-id: npm_token` reicht den eigenen `GITHUB_TOKEN` des Workflows als BuildKit-Secret in den Build — auch in Dependabot-Läufen, die keine Actions-Secrets erhalten. Der Token ist dabei **nicht** nur lesend: Er trägt die Rechte von `docker-build.yml` (u. a. `contents: write` und `packages: write`) und ist für jeden Prozess im `RUN` lesbar, der ihn mountet. Deshalb nur im Install-`RUN` mounten, wo möglich `npm ci --ignore-scripts`, dort kein `set -x`. Siehe [Docker Build → Build Secrets](./workflows/docker-build.md#build-secrets).

### Fork-Automation & Wartung (PAT)

| Secret | Workflows | Beschreibung | Einrichtung |
|--------|-----------|--------------|-------------|
| `PAT_READWRITE_ORGANISATION` | sync-upstream, modules-auto-maintenance, modules-docker-base-image-monitor | PAT für Pushes/Commits, die **Folge-Workflows triggern** (ein `GITHUB_TOKEN`-Push tut das nicht). Bei `sync-upstream` nötig, damit der `workspace`-Push den Build startet. Beim Base-Image-Monitor (Pflicht) zusätzlich für die Digest-Variablen `<VAR>` und `<VAR>_PENDING`, den `workflow_dispatch` des Release-Workflows und das Lesen von dessen Ergebnis. In `modules-auto-maintenance` auch für den GHCR-Login, wenn kein `MAINTENANCE_TOKEN` gesetzt ist. | [github.com/settings/tokens](https://github.com/settings/tokens) → Classic: Scopes `repo` + `workflow` (+ `read:packages`, siehe unten) · Fine-grained: **Contents** + **Variables** + **Actions** + **Workflows** + **Issues** (Read/Write) |
| `MAINTENANCE_TOKEN` | modules-auto-maintenance | Empfohlener Name für den PAT der Auto-Wartung. Reihenfolge: `MAINTENANCE_TOKEN` → `PAT_READWRITE_ORGANISATION` → `GITHUB_TOKEN` (kann keine Variablen schreiben, also kein Base-Image-Monitoring; den Release dispatcht er nur, wenn der Caller `actions: write` gewährt). Wird auch für den GHCR-Login genutzt. | Classic: `repo` (+ `read:packages`, siehe unten) · Fine-grained: **Contents** + **Variables** + **Actions** (Read/Write) |
| `REGISTRY_READ_TOKEN` | modules-docker-base-image-monitor | **Optional.** GHCR-Login für Registries **außerhalb** dieser Enterprise. Ohne ihn liest der Monitor die Manifeste mit `github.token`. | Classic: `read:packages` |

> **Registry-Login der Base-Image-Checks:** `modules-docker-base-image-monitor` nutzt für den GHCR-Login **nicht** den PAT, sondern `github.token` — der **aufrufende** Workflow muss dafür `packages: read` gewähren (auch org-übergreifend innerhalb der Enterprise); `PAT_READWRITE_ORGANISATION` braucht dort keinen Packages-Scope. `modules-auto-maintenance` loggt sich dagegen mit `MAINTENANCE_TOKEN` bzw. `PAT_READWRITE_ORGANISATION` ein: Dieser PAT braucht `read:packages`, wenn **interne oder private** Images überwacht werden. Fehlt der Scope, gelingt der Login und der anschließende Manifest-Zugriff wird abgelehnt — ein lauter, aber leicht fehlzudeutender Fehler. Siehe [GHCR Internal Visibility](./ghcr-internal-visibility.md) und [Docker Base Image Monitor → Secrets](./workflows/modules-docker-base-image-monitor.md#secrets).

> **Docker Maintenance (Dependabot)** (`docker-maintenance-dependabot.yml`) benötigt **kein** Pflicht-Secret: Es merged mit dem `GITHUB_TOKEN` des Jobs, dessen Rechte allein der aufrufende Workflow festlegt (`contents: write`, `pull-requests: write`, in privaten Repositories zusätzlich `checks: read`, `statuses: read`, `actions: read`; mit `release-workflow` — der Release-Workflow wird nach dem Merge per `workflow_dispatch` gestartet — `actions: write` statt `actions: read`). Siehe [Docker Maintenance → Permissions](./workflows/docker-maintenance.md#permissions). Optional ist `DEPENDABOT_REBASE_TOKEN` (nächster Abschnitt, **Dependabot**-Secret): Hat sich der Base-Branch seit dem CI-Lauf bewegt, merged der Workflow nicht, sondern bittet Dependabot per `@dependabot rebase` um einen Rebase — diesen Befehl nimmt Dependabot nur von Benutzern mit Push-Rechten an, nicht vom `GITHUB_TOKEN`. Dependabots eigene Registry-Secrets: nächster Abschnitt.

> Als **Organization Secret** hinterlegen (gilt dann für alle Repos) — oder als **Repository-Secret** pro Fork, falls dieser unter einem **persönlichen Account** liegt (dort gibt es keine Org-Secrets). Fehlt der PAT, laufen Sync & Merge weiterhin, aber der nachgelagerte Build wird **nicht** automatisch getriggert (Warnung im Log).

### Dependabot (eigener Secret-Store!)

Nur nötig, wenn Dependabot **interne oder private** Base-Images aktualisieren soll — oder, für `DEPENDABOT_REBASE_TOKEN`, wenn Dependabot-PRs auf einem bewegten Base-Branch automatisch neu getestet werden sollen.

| Secret | Workflows | Beschreibung | Einrichtung |
|--------|-----------|--------------|-------------|
| `DEPENDABOT_GHCR_USER` | — (Dependabot selbst) | GitHub-Benutzername, zu dem der Token gehört | Settings → Secrets and variables → **Dependabot** |
| `DEPENDABOT_GHCR_TOKEN` | — (Dependabot selbst) | PAT mit `read:packages` | [github.com/settings/tokens](https://github.com/settings/tokens) → Classic: `read:packages` |
| `DEPENDABOT_REBASE_TOKEN` | docker-maintenance-dependabot | **Optional.** Postet `@dependabot rebase`, wenn sich der Base-Branch seit dem CI-Lauf eines Dependabot-PRs bewegt hat (nur die von CI getestete Kombination wird gemerged). Muss einem Benutzer **mit Push-Rechten** gehören — Befehle vom `GITHUB_TOKEN` (`github-actions[bot]`) lehnt Dependabot ab. Wird nur für diesen einen Kommentar genutzt. Ohne ihn bleibt ein solcher PR mit Hinweis offen. Siehe [Docker Maintenance → The rebase token](./workflows/docker-maintenance.md#the-rebase-token) | Fine-grained PAT: **Pull requests** (Read/Write), nur die betroffenen Repositories, kurze Laufzeit, möglichst eines **Maschinen-Benutzers** (*Pull requests: write* erlaubt auch Reviews; ein Approval eines Benutzers mit Push-Rechten zählt für Required Reviews) · als **Dependabot**-Secret (Repository oder Organisation) |

> **Achtung, häufige Fehlerquelle:** Dependabot liest **nicht** aus den Actions-Secrets, sondern aus einem **separaten Store** (*Settings → Secrets and variables → **Dependabot***). Der automatische `GITHUB_TOKEN` steht dort nicht zur Verfügung. Ohne diese Secrets fragt Dependabot die Registry anonym ab, wird abgewiesen und meldet **"keine Updates"** — still und dauerhaft. Template und Anleitung: [`.github/config/docker-maintenance-dependabot/dependabot.yml`](../.github/config/docker-maintenance-dependabot/dependabot.yml), Hintergrund: [GHCR Internal Visibility](./ghcr-internal-visibility.md).
>
> Für **Renovate** gilt dasselbe mit einer eigenen Einrichtung — siehe [`.github/config/docker-maintenance-renovate/README.md`](../.github/config/docker-maintenance-renovate/README.md).

### .NET

| Secret | Workflows | Beschreibung | Einrichtung |
|--------|-----------|--------------|-------------|
| `DOTNET_SIGNKEY_BASE64` | dotnet-build, dotnet-nuget | Base64-kodierter SNK Key für Assembly Signing | `base64 -w 0 MyKey.snk` |
| `DOTNET_NUGET_PUBLISH_API_KEY` | dotnet-build | NuGet.org API Key | [nuget.org](https://www.nuget.org) → API Keys |
| `NUGET_API_KEY` | dotnet-build | Alternative für NuGet API Key | [nuget.org](https://www.nuget.org) → API Keys |
| `DOTNET_SIGNING_CERTIFICATE_BASE64` | dotnet-desktop-build, dotnet-package-msi | Base64-kodiertes Code Signing Zertifikat (.pfx) | `base64 -w 0 cert.pfx` |
| `DOTNET_SIGNING_CERTIFICATE_PASSWORD` | dotnet-desktop-build, dotnet-package-msi | Passwort für das Signing Zertifikat | Zertifikat-Passwort |
| `DOTNET_NUGET_RESTORE_CREDENTIALS` | dotnet-build, dotnet-desktop-build, dotnet-publish-binaries, dotnet-publish-library | PAT für **Restore** aus einem privaten Feed (GitHub Packages: Scope `read:packages`) | GitHub → Settings → Developer settings → Personal access tokens |

> **Restore ist nicht Publish.** `DOTNET_NUGET_RESTORE_CREDENTIALS` enthält **nur den PAT**; der Workflow setzt daraus `Username=…;Password=…` zusammen und exportiert es als
> `NuGetPackageSourceCredentials_<Quelle>`. NuGet liest diese Variable **vor** jeder `nuget.config`, deshalb landet das Credential nie in einer Datei und die
> `nuget.config` des Repositories bleibt inklusive `packageSourceMapping` unverändert.
>
> Ein NuGet.org-**API-Key** (`DOTNET_NUGET_PUBLISH_API_KEY`, `NUGET_API_KEY`) ist ein Publish-Credential und wird von GitHub Packages für Restore **nicht** akzeptiert —
> die beiden dürfen nicht vermischt werden.
>
> Zusätzlich nötig ist der Input `nuget-source-name`: der Key der Paketquelle in der `nuget.config`, **exakt** in derselben Schreibweise. NuGet löst die Variable über
> `Environment.GetEnvironmentVariable` auf — unter Windows case-insensitiv, unter Linux case-**sensitiv**. Ein falsch geschriebener Key baut auf `windows-latest` grün
> durch und scheitert an dem Tag, an dem der Job auf `ubuntu-latest` umzieht. Die Workflows prüfen die Schreibweise vorab und brechen mit beiden Varianten im Fehlertext ab.

### Python

| Secret | Workflows | Beschreibung | Einrichtung |
|--------|-----------|--------------|-------------|
| `PYPI_API_TOKEN` | python-build, python-publish | PyPI API Token für Publishing | [pypi.org](https://pypi.org) → Account Settings → API Tokens |
| `TEST_PYPI_API_TOKEN` | python-build | TestPyPI API Token | [test.pypi.org](https://test.pypi.org) → Account Settings → API Tokens |

### Node.js

| Secret | Workflows | Beschreibung | Einrichtung |
|--------|-----------|--------------|-------------|
| `NPM_REGISTRY_PUBLISH_TOKEN` | nodejs-build | npm Granular Access Token. Nur nötig wenn `publish-provenance: false`. Bei OIDC Trusted Publishing (Default) wird kein Token benötigt. | [npmjs.com](https://www.npmjs.com) → Access Tokens |
| `GITHUB_PACKAGES_TOKEN` | nodejs-build | GitHub Token für Publishing zu GitHub Packages | Automatisch oder PAT |

### Security Scanning

| Secret | Workflows | Beschreibung | Einrichtung |
|--------|-----------|--------------|-------------|
| `GITLEAKS_LICENSE` | modules-security-scan, modules-pr-validation, python-semantic-release (Action `security-scan`) | License Key für `gitleaks/gitleaks-action`; nur gelesen, wenn Gitleaks per Engine-Input `'gitleaks'` eingeschaltet ist. Pull-Requests privater und interner Repositories ohne `pull-requests: read` (bei modules-security-scan immer) scannt die Gitleaks-CLI ohne License | [gitleaks.io](https://gitleaks.io) → kostenloser License Key (Formular) |
| `FOSSA_API_KEY` | license-compliance | FOSSA License Scanning | [fossa.com](https://fossa.com) → Account Settings |

> **Gitleaks ist opt-in (seit Oktober 2026).** Standardmäßig läuft Gitleaks in keinem Template,
> `GITLEAKS_LICENSE` wird dann nicht gebraucht. Einschalten (`scan-engine: 'gitleaks'`,
> `security-scan-engine: 'gitleaks'` bzw. `security-engine: 'gitleaks'`) in Repositories **ohne**
> GitHub Secret Scanning und Push Protection — siehe
> [Gitleaks ist opt-in](./security/native-secret-scanning.md#gitleaks-is-opt-in). Ist es
> eingeschaltet, verlangt `gitleaks-action` die License in **Organisations**-Repositories
> (persönliche Repositories brauchen keine) und bricht ohne sie mit „missing gitleaks license“ ab.
>
> **Dependabot:** Von Dependabot ausgelöste Läufe erhalten **keine** Actions-Secrets. Wer Gitleaks
> einschaltet und Dependabot-PRs hat, muss `GITLEAKS_LICENSE` zusätzlich als **Dependabot-Secret**
> anlegen (*Settings → Secrets and variables → **Dependabot***, oder auf Organisationsebene),
> sonst scheitert der Secret-Scan auf jedem Dependabot-Lauf, der `gitleaks-action` nutzt
> (Pull-Requests privater Repositories über `modules-security-scan` nicht, siehe unten):
>
> ```bash
> gh secret set GITLEAKS_LICENSE --app dependabot --org your-org --visibility all
> ```
>
> **Pull-Requests:** `gitleaks-action` liest die Commits eines Pull-Requests über die API und
> braucht dafür in privaten und internen Repositories `pull-requests: read`.
> `modules-security-scan` kann diesen Scope nicht weitergeben (ein aufgerufener Workflow kann
> das Token des Aufrufers nur einschränken). Die Action `security-scan` erkennt ein Token, das
> die Commits nicht lesen darf, und scannt sie mit der Gitleaks-CLI - diese Läufe, auch die von
> Dependabot, brauchen **keine** License. Wo das Token die Commits lesen darf (in öffentlichen
> Repositories jedes Token, sonst eines mit dem Scope wie bei `modules-pr-validation`), läuft
> `gitleaks-action` unverändert und braucht sie weiterhin.
> Details: [How Gitleaks scans each event](./workflows/modules-security-scan.md#how-gitleaks-scans-each-event).
>
> Die Action `gitleaks-scan` (genutzt von `makefile-build` und `security-scan-meta`) installiert
> das Gitleaks-Binary direkt und braucht **keine** License.

> **`GITGUARDIAN_API_KEY` wird nicht mehr verwendet.** GitGuardian wurde im Oktober 2026 aus
> den Security-Workflows entfernt (im CI wurde nur der letzte Commit gescannt, Funde konnten
> nicht gemeldet werden). Die Workflows nehmen das Secret noch an, damit kein Aufrufer bricht,
> lesen es aber nicht. Das Organization Secret kann gelöscht werden.

> **Kein Secret nötig:** `modules-trufflehog-scan`, `modules-zizmor-scan`, `modules-codeql` und `modules-dependency-review` benötigen **kein** zusätzliches Secret — sie laufen mit dem automatischen `GITHUB_TOKEN`. (TruffleHog verifiziert nur die *gefundenen* Credentials, es gibt keinen TruffleHog-Service-Key.)

### Notifications

Nur die Teams-Quellen dieses Repositories (Action `teams-notification`, Workflow
`teams-notifications.yml` und ihre Beispiele) lesen diese Secrets. Teams-Benachrichtigungen
wurden am 2026-07-21 org-weit entfernt - für andere Repositories nicht einrichten.

| Secret | Workflows | Beschreibung | Einrichtung |
|--------|-----------|--------------|-------------|
| `TEAMS_WEBHOOK_URL` | teams-notification | Microsoft Teams Incoming Webhook | Teams Channel → Connectors → Incoming Webhook |
| `TEAMS_WEBHOOK_PROD` | teams-notification | Webhook für Production Channel | Teams Channel → Connectors |
| `TEAMS_WEBHOOK_DEV` | teams-notification | Webhook für Development Channel | Teams Channel → Connectors |
| `TEAMS_WEBHOOK_STAGING` | teams-notification | Webhook für Staging Channel | Teams Channel → Connectors |
| `TEAMS_WEBHOOK_SECURITY` | teams-notification | Webhook für Security Channel | Teams Channel → Connectors |

### Deployment

| Secret | Workflows | Beschreibung | Einrichtung |
|--------|-----------|--------------|-------------|
| `COOLIFY_API_TOKEN` | coolify-deploy | Coolify API Token | Coolify Dashboard → API Tokens |

### CDN / Static Asset Deployment

Secrets für Projekte, die statische Assets auf CDN-Zonen oder S3-kompatible Storages deployen (z.B. `bauer-group/COM-SharedLandingPages` via `scripts/deploy/`). Namen sind Konvention — die tatsächlichen Env-Var-Namen stehen in `deploy/zones.json` des jeweiligen Projekts unter `accessKeyEnv` / `accessKeyIdEnv` / `secretAccessKeyEnv` / `zoneIdEnv` / `apiTokenEnv`.

#### BunnyCDN Storage

| Secret | Beschreibung | Einrichtung |
|--------|--------------|-------------|
| `BUNNY_<ZONE>_ACCESS_KEY` | Pro-Storage-Zone Zugangsschlüssel (nicht der globale Account API Key) | [dash.bunny.net](https://dash.bunny.net/) → Storage → Zone → **FTP & API Access** → Feld "Password" |

> Mehrere Bunny-Zonen im selben Repo: jeder Zone ihren eigenen Secret-Namen geben (`BUNNY_WIDGETS_ACCESS_KEY`, `BUNNY_DOCS_ACCESS_KEY`, …).

#### Cloudflare R2 + CDN

R2 nutzt S3-kompatible Credentials für Uploads; CDN-Cache-Purge benötigt zusätzlich einen Cloudflare API Token und die Zone-ID.

| Secret | Beschreibung | Einrichtung |
|--------|--------------|-------------|
| `R2_ACCESS_KEY_ID` | S3-kompatibler Access Key für R2 | [dash.cloudflare.com](https://dash.cloudflare.com/) → R2 → **Manage R2 API Tokens** → Create (Object R/W, bucket-scoped) |
| `R2_SECRET_ACCESS_KEY` | S3-kompatibler Secret Key | Wird mit Access Key ID einmalig zusammen angezeigt |
| `CF_ZONE_ID` | Zone-ID der Cloudflare-Zone (32-Zeichen-Hex) | Zone-Übersicht → rechte Sidebar → API-Sektion → **Zone ID** (nicht die Account ID darunter) |
| `CF_PURGE_TOKEN` | API Token mit `Zone.Cache Purge` Permission, zone-scoped | [dash.cloudflare.com](https://dash.cloudflare.com/) → My Profile → API Tokens → **Create Token** → Custom → Permission: `Zone → Cache Purge → Purge` → Zone Resources: Specific Zone |

> **Jurisdiction-Pinning:** EU-Buckets benötigen den `.eu.r2.cloudflarestorage.com` Endpoint, FedRAMP den `.fedramp.` Endpoint. Der Endpoint gehört in `deploy/zones.json` (nicht in Secrets) und überschreibt den default-konstruierten Endpoint aus der Account-ID.
>
> **Zweite CF-Zone im selben Repo:** Shared Namen bleiben für die erste Zone (`R2_ACCESS_KEY_ID`, `CF_ZONE_ID`, …), weitere Zonen nutzen Zone-Präfixe (`R2_DOCS_ACCESS_KEY_ID`, `CF_DOCS_ZONE_ID`, …).

#### S3-kompatible Storage (AWS, Hetzner, MinIO, Backblaze B2, Wasabi)

Für R2-Buckets **ohne** gekoppelte CDN-Cache-Invalidierung siehe Cloudflare-R2-Sektion oben — der S3-Provider macht nur Upload, keinen Purge.

| Secret | Beschreibung | Einrichtung |
|--------|--------------|-------------|
| `S3_ACCESS_KEY_ID` | Generischer S3 Access Key | Provider-Dashboard (AWS IAM, Hetzner Object-Storage UI, MinIO Console, …) |
| `S3_SECRET_ACCESS_KEY` | Generischer S3 Secret | Wird mit Access Key ID einmalig zusammen angezeigt |

> Mehrere Buckets im selben Repo: Bucket-Präfixe nutzen (`S3_DOCS_ACCESS_KEY_ID`, `S3_DOCS_SECRET_ACCESS_KEY`, …). Endpoint und Region stehen in `deploy/zones.json`, nicht in Secrets.

### AI / Claude Code

| Secret | Workflows | Beschreibung | Einrichtung |
|--------|-----------|--------------|-------------|
| `CLAUDE_CODE_OAUTH_TOKEN` | claude-code | Claude Code OAuth Token | [claude.ai](https://claude.ai) OAuth Setup |
| `ANTHROPIC_API_KEY` | claude-code | Anthropic API Key | [console.anthropic.com](https://console.anthropic.com) → API Keys |

### Shopware

| Secret | Workflows | Beschreibung | Einrichtung |
|--------|-----------|--------------|-------------|
| `SHOPWARE_ACCOUNT_EMAIL` | shopware5-build | Shopware Account E-Mail | Shopware Account |
| `SHOPWARE_ACCOUNT_PASSWORD` | shopware5-build | Shopware Account Passwort | Shopware Account |
| `COMPOSER_AUTH_JSON` | php-build, shopware5-build | Composer auth.json Inhalt | JSON mit Repository-Credentials |

### Cross-Repository Access

| Secret | Workflows | Beschreibung | Einrichtung |
|--------|-----------|--------------|-------------|
| `PAT_READONLY_ORGANISATION` | meta-repository-sync, etc. | Personal Access Token mit `read:org` Scope | GitHub → Settings → Developer Settings → PAT |

## Organization vs Repository Secrets

### Organization Secrets (empfohlen)

Secrets die für **alle Repositories** gelten sollen:

```
GitHub Organization → Settings → Secrets and variables → Actions → New organization secret
```

**Empfohlene Organization Secrets:**
- `CODECOV_TOKEN` (Global Upload Token)
- `DOCKER_USERNAME` / `DOCKER_PASSWORD`
- `GITLEAKS_LICENSE` (nur für Repositories, die Gitleaks einschalten; zusätzlich als Dependabot-Secret)
- `SONARQUBE_TOKEN` / `SONARQUBE_HOST_URL`
- `NUGET_API_KEY`
- `DOTNET_NUGET_RESTORE_CREDENTIALS`
- `PYPI_API_TOKEN`
- `PAT_READONLY_ORGANISATION`

### Repository Secrets

Secrets die nur für **ein spezifisches Repository** gelten:

```
Repository → Settings → Secrets and variables → Actions → New repository secret
```

**Typische Repository Secrets:**
- `DOTNET_SIGNKEY_BASE64` (projektspezifischer Signing Key)
- `COOLIFY_API_TOKEN` (projektspezifisches Deployment)
- Umgebungsspezifische Credentials

## Secrets erstellen

### Base64-Encoding (für Binärdateien)

```bash
# Linux/macOS
base64 -w 0 < MyKey.snk > MyKey.snk.base64
cat MyKey.snk.base64

# Windows (PowerShell)
[Convert]::ToBase64String([IO.File]::ReadAllBytes("MyKey.snk"))
```

### GitHub CLI

```bash
# Organization Secret
gh secret set CODECOV_TOKEN --org your-org --body "your-token-value"

# Repository Secret
gh secret set DOTNET_SIGNKEY_BASE64 --body "$(base64 -w 0 < MyKey.snk)"
```

### Bulk-Sync via `.env`

Für Bulk-Pflege vieler Secrets aus einem lokalen `.env` — push UND pruning obsoleter Einträge — steht das Tool `gh-secrets-sync` in [DeveloperTools](https://github.com/bauer-group/DeveloperTools) bereit:

```bash
devtools run gh-secrets-sync.py --dry-run   # Plan anzeigen
devtools run gh-secrets-sync.py             # Apply mit Bestätigung vor Deletes
devtools run gh-secrets-sync.py --yes       # CI-safe ohne Prompt
devtools run gh-secrets-sync.py -R owner/repo   # anderes Ziel-Repo
```

**Safety-Konvention:** Das Tool löscht nur GitHub-Secrets, die im `.env.example` des jeweiligen Repos als Allowlist aufgelistet sind — externe Secrets wie `TEAMS_WEBHOOK_URL`, `CODECOV_TOKEN` oder `PAT_READONLY_ORGANISATION` bleiben unsichtbar für den Sync und werden nie angetastet.

## Workflow-spezifische Secrets

### dotnet-build.yml

```yaml
secrets:
  DOTNET_SIGNKEY_BASE64: ${{ secrets.DOTNET_SIGNKEY_BASE64 }}      # Assembly Signing
  DOTNET_NUGET_PUBLISH_API_KEY: ${{ secrets.NUGET_API_KEY }}       # NuGet Publishing (schreibend)
  DOTNET_NUGET_RESTORE_CREDENTIALS: ${{ secrets.DOTNET_NUGET_RESTORE_CREDENTIALS }}  # Privater Feed (lesend)
  CODECOV_TOKEN: ${{ secrets.CODECOV_TOKEN }}                       # Coverage Upload
  DOCKER_REGISTRY_USERNAME: ${{ secrets.DOCKER_USERNAME }}         # Docker Push
  DOCKER_REGISTRY_PASSWORD: ${{ secrets.DOCKER_PASSWORD }}         # Docker Push
```

### nodejs-build.yml

```yaml
# Mit OIDC Trusted Publishing (Default - kein NPM Token nötig):
secrets:
  CODECOV_TOKEN: ${{ secrets.CODECOV_TOKEN }}                        # Coverage Upload
  DOCKER_REGISTRY_USERNAME: ${{ secrets.DOCKER_USERNAME }}            # Docker Push
  DOCKER_REGISTRY_PASSWORD: ${{ secrets.DOCKER_PASSWORD }}            # Docker Push
```

```yaml
# Ohne OIDC (publish-provenance: false):
secrets:
  NPM_REGISTRY_PUBLISH_TOKEN: ${{ secrets.NPM_REGISTRY_PUBLISH_TOKEN }}  # NPM Publishing
  CODECOV_TOKEN: ${{ secrets.CODECOV_TOKEN }}                              # Coverage Upload
  DOCKER_REGISTRY_USERNAME: ${{ secrets.DOCKER_USERNAME }}                 # Docker Push
  DOCKER_REGISTRY_PASSWORD: ${{ secrets.DOCKER_PASSWORD }}                 # Docker Push
```

### python-build.yml

```yaml
secrets:
  PYPI_API_TOKEN: ${{ secrets.PYPI_API_TOKEN }}           # PyPI Publishing
  TEST_PYPI_API_TOKEN: ${{ secrets.TEST_PYPI_API_TOKEN }} # TestPyPI Publishing
  CODECOV_TOKEN: ${{ secrets.CODECOV_TOKEN }}             # Coverage Upload
```

### modules-docker-base-image-monitor.yml

```yaml
permissions:
  contents: read
  packages: read                  # GHCR-Login mit github.token (interne/private Images)
jobs:
  check:
    uses: bauer-group/automation-templates/.github/workflows/modules-docker-base-image-monitor.yml@main
    secrets: inherit              # PAT_READWRITE_ORGANISATION (Pflicht), REGISTRY_READ_TOKEN (optional)
```

### docker-build.yml

```yaml
secrets:
  DOCKER_USERNAME: ${{ secrets.DOCKER_USERNAME }}         # Docker Hub: Push (dockerhub/both), Pull-Login (ghcr, optional)
  DOCKER_PASSWORD: ${{ secrets.DOCKER_PASSWORD }}         # Docker Hub: Push (dockerhub/both), Pull-Login (ghcr, optional)
  COSIGN_PRIVATE_KEY: ${{ secrets.COSIGN_PRIVATE_KEY }}   # Image Signing
  COSIGN_PASSWORD: ${{ secrets.COSIGN_PASSWORD }}         # Cosign Key Password
```

## Troubleshooting

### Secret nicht gefunden

```
Error: Input required and not supplied: api-key
```

**Lösung:** Secret in Organization oder Repository Settings hinzufügen.

### Secret leer oder ungültig

```
Error: Authentication failed
```

**Lösung:**
1. Secret-Wert prüfen (keine führenden/nachfolgenden Leerzeichen)
2. Token-Berechtigungen prüfen
3. Token-Ablaufdatum prüfen

### Base64-Encoding Probleme

```
Error: Invalid base64 input
```

**Lösung:** Sicherstellen, dass `-w 0` (keine Zeilenumbrüche) verwendet wird:
```bash
base64 -w 0 < file.bin
```

## Siehe auch

- [GitHub Encrypted Secrets Documentation](https://docs.github.com/en/actions/security-guides/encrypted-secrets)
- [Self-Hosted Runner Documentation](./self-hosted-runners.md)
- [Workflow Documentation](./workflows/)
