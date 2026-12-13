package web

import "embed"

// Files is the browser app. Icons are drawn by the server.
//
//go:embed index.html app.css app.js manifest.webmanifest sw.js
var Files embed.FS
