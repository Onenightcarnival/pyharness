export const sidebarMarkup = `
<aside class="sidebar" id="sidebar">
  <div class="logoRow" id="logoRow">
    <span class="brand"><svg class="brandMark"><use href="#i-mark"/></svg><span class="brandName">PyxisHarness</span></span>
    <button class="iconButton collapseSidebar" id="collapse" data-i18n-title="collapse"><svg class="ico"><use href="#i-panel"/></svg></button>
  </div>
  <div class="workbenchSwitch" id="workbenchSwitch" role="tablist" hidden></div>
  <button class="newSession" id="newSession" data-i18n-title="newSession"><svg class="ico"><use href="#i-plus-circle"/></svg><span data-i18n="newSession"></span></button>
  <nav class="panelList">
    <button class="panelRow" id="navPlugins" data-i18n-title="plugins"><svg class="ico"><use href="#i-plug"/></svg><span data-i18n="plugins"></span><span class="count" id="pluginCount"></span></button>
    <span id="panelSlots" style="display:contents"></span>
  </nav>
  <div class="region">
    <div class="regionHead"><span data-i18n="workspaces"></span><button class="iconButton sm" id="searchToggle" data-i18n-title="searchSessions"><svg class="ico"><use href="#i-search"/></svg></button><button class="iconButton sm" id="viewOptions" data-i18n-title="viewOptions"><svg class="ico"><use href="#i-sliders"/></svg></button><button class="iconButton sm" id="addWorkspace" data-i18n-title="addWorkspace"><svg class="ico"><use href="#i-folder-plus"/></svg></button></div>
    <div class="searchRow" id="searchRow" hidden><input class="input" id="searchInput" data-i18n-placeholder="searchPlaceholder" autocomplete="off"></div>
    <div class="sessions" id="sessions"></div>
  </div>
  <div class="foot">
    <button class="moreRow" id="moreButton" data-i18n-title="more"><svg class="ico"><use href="#i-dots"/></svg><span data-i18n="more"></span><span class="profileMeta status" id="profileMeta"><span class="dot" data-state="warn"></span></span></button>
    <span id="profileName" hidden>–</span>
  </div>
</aside>
`;
