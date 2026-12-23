export const conversationMarkup = `
<div class="conversation" id="chatView" data-phase="hero">
  <div class="scrollBody" id="scroll">
    <div class="hero" id="hero">
      <div class="headline"><svg class="heroMark"><use href="#i-mark"/></svg><span data-i18n="headline"></span></div>
      <div class="workspaceRow"><span class="chip" id="heroWorkspace" role="button" tabindex="0"><svg class="ico"><use href="#i-folder"/></svg><span class="label">workspace</span><svg class="ico chev"><use href="#i-chev-down"/></svg></span><span class="chip" id="heroPreset" role="button" tabindex="0"><svg class="ico"><use href="#i-mode"/></svg><span class="label"></span><svg class="ico chev"><use href="#i-chev-down"/></svg></span><span class="chip" id="heroEngine" role="button" tabindex="0" hidden><svg class="ico"><use href="#i-cpu"/></svg><span class="label"></span><svg class="ico chev"><use href="#i-chev-down"/></svg></span><span class="chip" id="heroTemporary" role="button" tabindex="0" aria-pressed="false"><svg class="ico"><use href="#i-eye-off"/></svg><span class="label" data-i18n="temporaryChat"></span></span></div>
      <div class="composerSlot" id="heroComposer"></div>
    </div>
    <div class="column" id="log"></div>
    <div class="composerSeat" id="composerSeat">
      <div class="notice" id="notice" hidden></div>
      <div id="approval"></div>
      <form class="card elev-soft" id="composer">
        <div class="attachStrip" id="attachStrip"></div>
        <div class="selStrip" id="selStrip"></div>
        <textarea id="input" rows="1"></textarea>
        <input type="file" id="fileInput" accept="image/png,image/jpeg,image/gif,image/webp" multiple hidden>
        <div class="cardRow">
          <div class="left">
            <button type="button" class="add" id="attachButton" data-i18n-title="attach"><svg class="ico"><use href="#i-plus"/></svg></button>
            <span class="selectChip" id="modeChip" role="button" tabindex="0"><svg class="ico lead"><use href="#i-pencil"/></svg><span class="label"></span><svg class="ico chev"><use href="#i-chev-down"/></svg></span>
            <span class="dock" id="composerDock"></span>
          </div>
          <div class="right">
            <span class="selectChip" id="modelChip" role="button" tabindex="0" data-i18n-title="modelChip"><span class="label">model</span></span>
            <button class="send" id="send" type="submit" data-i18n-title="send" disabled><svg class="ico"><use href="#i-arrow-up"/></svg></button>
          </div>
        </div>
      </form>
    </div>
  </div>
</div>
`;
