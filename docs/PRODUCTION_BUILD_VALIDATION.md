# Production build validation

Run on a build host with enough free Docker storage for all intermediate layers. Rootless VFS can use substantially more space than the compressed image sizes. Preserve database, document and browser-profile volumes.

```sh
docker build -f backend/Dockerfile -t jobrovo-backend .
docker build -f frontend/Dockerfile -t jobrovo-frontend .
docker build -f browser/Dockerfile -t jobrovo-browser .
```

A managed proxy may require the existing `dependency_ca` BuildKit secret during dependency installation. Do not copy CA or integration credentials into image layers. Worker, scheduler and migration reuse the backend image. The browser build contains the controlled fixture runtime.

The phase backend Dockerfile built successfully with cached dependency layers. Next.js lint and the standalone production build passed. The frontend Docker build exhausted local VFS storage during dependency installation. The existing browser test container ran the updated code and Chromium launcher. Clean frontend and browser image builds remain release gates.

## Phase 10 results

The frontend Dockerfile now installs locked dependencies, builds Next.js and removes build-only files in one layer. The frontend image built successfully from source. The local image ID was `sha256:e509ae52aaff9e9bdb2b975cdbe1b4bc7c3cbdf0a801b0b8113b328cf817b991` and its Docker-reported size was 271,354,450 bytes. A read-only container served `/health` and the branded login page. The noVNC 1.7.0 client is packaged by Next.js. The browser worker image provides server-side Chromium, Xvfb and x11vnc.

The browser attempt ran `docker build --secret "id=dependency_ca,src=$CODEX_PROXY_CERT" -f browser/Dockerfile -t jobrovo-phase10-browser .` with about 1.1 GiB initially free. Debian installed Chromium 156.0.8078.129, Xvfb and x11vnc. Docker VFS exhausted storage while preparing the next layer for Python dependencies, with `no space left on device` under `/usr/lib/chromium/locales`. The clean browser image remains unverified. For the retry, provision at least several additional GiB, starting with 5 GiB of extra space on this VFS host, or use a dedicated builder with a copy-on-write storage driver. This is a conservative allowance, not a measured minimum. Preserve existing volumes and use the exact Dockerfiles above.

The backend also built from the release source, reusing cached locked dependency layers. Its local image ID was `sha256:dfb77f36ad2a0a8ffc78f48d4e9194f1d0e472415ed19b8d92ef06e47fb9a357` and its Docker-reported size was 235,952,641 bytes. Worker, scheduler and migration reuse that image.
