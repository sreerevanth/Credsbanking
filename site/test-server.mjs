
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';

const PORT = 4173;
const ROOT = process.cwd();

const server = http.createServer((req, res) => {
  const urlPath = decodeURIComponent(
    new URL(req.url, `http://127.0.0.1:${PORT}`).pathname
  );

  const requestedPath = path.join(ROOT, urlPath);

  if (fs.existsSync(requestedPath) && fs.statSync(requestedPath).isFile()) {
    const extension = path.extname(requestedPath);

    const mimeTypes = {
      '.html': 'text/html',
      '.css': 'text/css',
      '.js': 'text/javascript',
      '.svg': 'image/svg+xml',
      '.png': 'image/png',
      '.jpg': 'image/jpeg',
      '.webp': 'image/webp',
      '.woff2': 'font/woff2',
    };

    const contentType = mimeTypes[extension] || 'application/octet-stream';

    res.writeHead(200, { 'Content-Type': contentType });
    fs.createReadStream(requestedPath).pipe(res);
  } else {
    const errorPage = path.join(ROOT, '404.html');

    res.writeHead(404, { 'Content-Type': 'text/html; charset=utf-8' });
    fs.createReadStream(errorPage).pipe(res);
  }
});

server.listen(PORT, '127.0.0.1', () => {
  console.log(`Test server running at http://127.0.0.1:${PORT}`);
});
