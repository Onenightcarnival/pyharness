import { icon } from './dom.js';

const FILE_KIND = { md: 'md', markdown: 'md', mdx: 'md', txt: 'text', log: 'text', py: 'code', js: 'code', mjs: 'code', cjs: 'code', ts: 'code', jsx: 'code', tsx: 'code', html: 'code', css: 'code', scss: 'code', sh: 'code', zsh: 'code', bash: 'code', rs: 'code', go: 'code', java: 'code', kt: 'code', c: 'code', h: 'code', cpp: 'code', hpp: 'code', rb: 'code', php: 'code', swift: 'code', sql: 'code', json: 'data', yaml: 'data', yml: 'data', toml: 'data', ini: 'data', cfg: 'data', csv: 'data', xml: 'data', lock: 'data', env: 'data', png: 'image', jpg: 'image', jpeg: 'image', gif: 'image', webp: 'image', svg: 'image', bmp: 'image', ico: 'image', avif: 'image', pdf: 'bin', zip: 'bin', gz: 'bin', tar: 'bin', whl: 'bin', sqlite3: 'bin', db: 'bin' };
const fileExt = (name) => (name.includes('.') ? name.slice(name.lastIndexOf('.') + 1).toLowerCase() : '');
export const fileKind = (name) => FILE_KIND[fileExt(name)] || 'text';
const CODE_LANG = { py: 'python', js: 'javascript', mjs: 'javascript', cjs: 'javascript', ts: 'typescript', sh: 'bash', zsh: 'bash', yml: 'yaml', md: 'markdown', rs: 'rust', kt: 'kotlin', rb: 'ruby' };
export const codeLang = (name) => CODE_LANG[fileExt(name)] || fileExt(name) || 'text';
export const fileIcon = (name) => icon('file', `ico ft-${fileKind(name)}`);
