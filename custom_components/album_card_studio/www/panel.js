class AlbumCardStudioPanel extends HTMLElement {
 set hass(value) { this._hass = value; }
 connectedCallback() {
  if(this.firstChild) { if(this._resize){window.addEventListener('resize',this._resize);window.visualViewport?.addEventListener('resize',this._resize);requestAnimationFrame(this._resize);} return; }
  const frame = document.createElement('iframe');
  frame.title = 'Album Card Studio';
  frame.style.cssText = 'border:0;width:100%;height:100%;display:block;background:transparent;flex:1;min-height:0';
  this.style.cssText = 'display:flex;flex-direction:column;width:100%;min-height:0;overflow:hidden;';
  const resize = () => {
   const top = this.getBoundingClientRect().top;
   const height = Math.max(0, (window.visualViewport?.height || window.innerHeight) - Math.max(0, top));
   this.style.height = height + 'px';
   frame.style.height = height + 'px';
  };
  this._resize = resize;
  window.addEventListener('resize', resize);
  window.visualViewport?.addEventListener('resize', resize);
  requestAnimationFrame(resize);
  frame.studioCall = message => {
   if(!this._hass?.user?.is_admin) return Promise.reject(new Error('Administrator access required'));
   return this._hass.callWS(message);
  };
  frame.studioSubscribe = callback => {
   if(!this._hass?.user?.is_admin) return Promise.reject(new Error('Administrator access required'));
   return this._hass.connection.subscribeEvents(callback, 'tag_scanned');
  };
  frame.studioWatchState = (entityId, callback) => {
   if(!this._hass?.user?.is_admin) return Promise.reject(new Error('Administrator access required'));
   return this._hass.connection.subscribeEvents(event => {
    if(event.data?.entity_id === entityId) callback(event.data.new_state);
   }, 'state_changed');
  };
  frame.studioServices = () => this._hass?.services?.esphome || {};
  frame.studioHasButton = entityId => Boolean(
   this._hass?.states?.[entityId] && this._hass.states[entityId].state !== 'unavailable'
  );
  frame.studioLanguage = () => this._hass?.locale?.language || this._hass?.language;
  frame.studioAction = (domain, service, data) => {
   if(!this._hass?.user?.is_admin) return Promise.reject(new Error('Administrator access required'));
   return this._hass.callService(domain, service, data);
  };
  frame.src = '/album_card_studio_static/studio.html?v=0.11.0';
  this.append(frame);
  requestAnimationFrame(resize);
 }
 disconnectedCallback(){if(this._resize){window.removeEventListener('resize',this._resize);window.visualViewport?.removeEventListener('resize',this._resize);}}
}
customElements.define('album-card-studio-panel', AlbumCardStudioPanel);
