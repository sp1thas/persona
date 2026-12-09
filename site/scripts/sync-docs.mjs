// Copies the repo's docs/*.md and the usage sections of README.md into the Starlight
// content folder, so docs/ and README.md stay the single source. The generated files are
// git-ignored; this runs before every `npm run dev` and `npm run build`.
import { mkdirSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const repo = join(here, '..', '..');
const out = join(here, '..', 'src', 'content', 'docs');
const BASE = '/veilkeep';
const REPO_URL = 'https://github.com/sp1thas/veilkeep/blob/main';

// README sections published as the "Usage" page, in this order.
const README_SECTIONS = ['Daily use', 'Commands', 'The five tools apps get'];

// Rewrites relative links. `fromDir` is the repo-relative folder of the source file.
function rewriteLinks(text, fromDir) {
  return text.replace(/\]\(\s*([^)\s]+)\s*\)/g, (match, target) => {
    if (/^(https?:|mailto:|#)/.test(target)) return match;
    const [path, anchor] = target.split('#');
    const repoPath = join(fromDir, path).replaceAll('\\', '/');
    const hash = anchor ? `#${anchor}` : '';
    const doc = repoPath.match(/^docs\/((?:[\w-]+\/)?[\w-]+)\.md$/);
    if (doc) return `](${BASE}/${doc[1]}/${hash})`;
    return `](${REPO_URL}/${repoPath}${hash})`;
  });
}

// Turns a markdown file whose first line is `# Title` into Starlight front-matter + body.
function toPage(markdown, source, description) {
  const m = markdown.match(/^#\s+(.+)\n/);
  if (!m) throw new Error('page must start with a "# Title" line');
  const title = m[1].trim();
  const body = markdown.slice(m[0].length);
  const fm = [`title: ${JSON.stringify(title)}`];
  if (description) fm.push(`description: ${JSON.stringify(description)}`);
  fm.push(`editUrl: ${JSON.stringify(`${REPO_URL.replace('/blob/', '/edit/')}/${source}`)}`);
  return `---\n${fm.join('\n')}\n---\n${body}`;
}

function readmeUsage() {
  const readme = readFileSync(join(repo, 'README.md'), 'utf8').replaceAll('\r\n', '\n');
  const parts = readme.split(/^## /m);
  const chunks = README_SECTIONS.map((name) => {
    const part = parts.find((p) => p.startsWith(`${name}\n`));
    if (!part) throw new Error(`README.md has no "## ${name}" section`);
    return `## ${part.trimEnd()}\n`;
  });
  return `# Usage\n\n${chunks.join('\n')}`;
}

// docs/*.md, plus one level of subfolders (docs/integrations/*.md, docs/review/*.md), keeping the folder in the URL.
const SUBDIRS = ['integrations', 'review'];

mkdirSync(out, { recursive: true });
for (const name of readdirSync(out)) {
  if (name.endsWith('.md')) rmSync(join(out, name));
}
for (const dir of SUBDIRS) rmSync(join(out, dir), { recursive: true, force: true });

const docs = [];
for (const dir of ['', ...SUBDIRS]) {
  const from = join('docs', dir).replaceAll('\\', '/');
  const names = readdirSync(join(repo, from)).filter((n) => n.endsWith('.md'));
  if (names.length) mkdirSync(join(out, dir), { recursive: true });
  for (const name of names) {
    const rel = dir ? `${dir}/${name}` : name;
    const src = readFileSync(join(repo, from, name), 'utf8').replaceAll('\r\n', '\n');
    writeFileSync(join(out, rel), toPage(rewriteLinks(src, from), `docs/${rel}`));
    docs.push(rel);
  }
}
writeFileSync(
  join(out, 'usage.md'),
  toPage(rewriteLinks(readmeUsage(), '.'), 'README.md', 'What to say to your apps, the CLI commands and the MCP tools.'),
);
console.log(`synced ${docs.length} docs and the README usage sections into ${out}`);
