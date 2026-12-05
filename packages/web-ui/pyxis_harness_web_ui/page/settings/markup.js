export const settingsMarkup = `
<div class="modal" id="settingsModal" hidden>
  <div class="settingsCard" role="dialog" aria-modal="true" aria-labelledby="settingsTitle">
    <div class="settingsHead"><h2 id="settingsTitle" data-i18n="settings"></h2><span class="spacer"></span><button type="button" class="iconButton" id="settingsClose" data-i18n-title="close"><svg class="ico"><use href="#i-x"/></svg></button></div>
    <div class="settingsBody">
      <div class="settingsNav" id="settingsNav" role="tablist">
        <button type="button" data-tab="general"><svg class="ico"><use href="#i-gear"/></svg><span data-i18n="tabGeneral"></span></button>
        <button type="button" data-tab="appearance"><svg class="ico"><use href="#i-sun"/></svg><span data-i18n="tabAppearance"></span></button>
        <button type="button" data-tab="models"><svg class="ico"><use href="#i-cpu"/></svg><span data-i18n="tabModels"></span></button>
        <button type="button" data-tab="presets"><svg class="ico"><use href="#i-mode"/></svg><span data-i18n="tabPresets"></span></button>
      </div>
      <div class="settingsContent" id="settingsContent"></div>
    </div>
  </div>
</div>
`;
