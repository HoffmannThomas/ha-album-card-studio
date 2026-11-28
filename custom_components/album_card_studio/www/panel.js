class AlbumCardStudioPanel extends HTMLElement {
 set hass(value) { this._hass = value; }
 connectedCallback() {
  if(this.firstChild) return;
  const frame = document.createElement('iframe');
  frame.title = 'Album Card Studio';
  frame.style.cssText = 'border:0;width:100%;height:100%;min-height:80vh;display:block';
  this.style.cssText = 'display:block;height:100%;';
  frame.studioCall = message => {
   if(!this._hass?.user?.is_admin) return Promise.reject(new Error('Administrator access required'));
   return this._hass.callWS(message);
  };
  frame.src = '/album_card_studio_static/studio.html?v=0.2.1';
  this.append(frame);
 }
}
customElements.define('album-card-studio-panel', AlbumCardStudioPanel);
