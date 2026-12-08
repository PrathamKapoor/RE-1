'use strict';
const fs = require('node:fs');
const path = require('node:path');

const output = path.join(__dirname, '.runtime', 'build', 'RelayAnnex.html');
const entry = fs.readFileSync(path.join(__dirname, 'index.html'), 'utf8');
const html = entry.replace(/<script src="(gameplay|level|render|browser)\.js"><\/script>/g, (_, source) =>
  '<script>\n' + fs.readFileSync(path.join(__dirname, source + '.js'), 'utf8') + '</script>');
fs.mkdirSync(path.dirname(output), { recursive: true });
fs.writeFileSync(output, html);
const bytes = fs.statSync(output).size;
console.log(JSON.stringify({ build: path.relative(process.cwd(), output), bytes,
  sha256: require('node:crypto').createHash('sha256').update(html).digest('hex') }));
