# Production build validation

Run on a build host with enough free Docker storage for all intermediate layers. Rootless VFS can use substantially more space than the compressed image sizes. Preserve database, document and browser-profile volumes.

```sh
docker build -f backend/Dockerfile -t jobrovo-backend .
docker build -f frontend/Dockerfile -t jobrovo-frontend .
docker build -f browser/Dockerfile -t jobrovo-browser .
```

A managed proxy may require the existing `dependency_ca` BuildKit secret during dependency installation. Do not copy CA or integration credentials into image layers. Worker, scheduler and migration reuse the backend image. The browser build contains the controlled fixture runtime.

The phase backend Dockerfile built successfully with cached dependency layers. Next.js lint and the standalone production build passed. The frontend Docker build exhausted local VFS storage during dependency installation. The existing browser test container ran the updated code and Chromium launcher. Clean frontend and browser image builds remain release gates.
