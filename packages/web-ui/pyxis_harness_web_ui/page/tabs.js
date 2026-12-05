import { changesTab } from './changes.js';
import { filesTab } from './files.js';
import { guideTab } from './guide.js';
import { T } from './i18n.js';
import { infoTab } from './info.js';
import { pdfRenderer } from './pdf.js';
import { previewTab } from './preview.js';
import { rbLayout, rbMounted, rbUnmount, renderRightbar } from './rightbar.js';
import { onSlot, slotRegister } from './slots.js';
import { state } from './state.js';

export function wire() {
  slotRegister('web-ui', { slot: 'file.renderers', key: 'pdf', label: 'PDF', order: 10, match: (name) => /\.pdf$/i.test(name) }, pdfRenderer);
  // A renderer that registers after a file's tab was drawn takes the tab over.
  onSlot('file.renderers', () => { const L = rbLayout(); if (rbMounted && L?.tabs.find((t) => t.id === rbMounted.id)?.kind === 'preview') { rbUnmount(); renderRightbar(); } });
  slotRegister('web-ui', { slot: 'rightbar.tabs', key: 'guide', label: T.start, icon: 'compass' }, guideTab);
  slotRegister('web-ui', { slot: 'rightbar.tabs', key: 'files', label: T.tabFiles, icon: 'folder', iconClass: 'ft-folder', guide: { title: T.guideFiles, description: T.guideFilesDesc, order: 10 } }, filesTab);
  slotRegister('web-ui', { slot: 'rightbar.tabs', key: 'preview', label: T.tabFiles, icon: 'file', contentId: (p) => p.path, title: (p) => String(p.path || '').split('/').pop() || '/' }, previewTab);
  slotRegister('web-ui', { slot: 'rightbar.tabs', key: 'info', label: T.tabInfo, icon: 'info', guide: { title: T.guideInfo, description: T.guideInfoDesc, order: 20 } }, infoTab);
  slotRegister('web-ui', { slot: 'rightbar.tabs', key: 'changes', label: T.changesTab, icon: 'branch', contentId: (p) => p.run, title: (p) => T.turnChanges((state.session?.changes || []).find((c) => c.run_id === p.run)?.seq ?? '?') }, changesTab);
}
