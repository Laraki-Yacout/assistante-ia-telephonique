/*
 * Appel vocal depuis le navigateur vers une assistante IA.
 * Le micro est envoyé au serveur (PCM 16 bits, 16 kHz) et la voix de l'IA est jouée en direct.
 *
 *   const appel = new AppelIA({ onEtat, onTexte, onResume, onFin, onErreur });
 *   await appel.demarrer({ clientId: 1, type: "reception", nom: "Sara", casque: false, token: "" });
 *   appel.raccrocher();
 */

const CODE_CAPTURE = `
class Capture16k extends AudioWorkletProcessor {
  constructor() {
    super();
    this.ratio = sampleRate / 16000;
    this.position = 0; this.somme = 0; this.nombre = 0;
    this.tampon = new Int16Array(320); this.n = 0;          // 20 ms
  }
  process(entrees) {
    const canal = entrees[0] && entrees[0][0];
    if (!canal) return true;
    for (let i = 0; i < canal.length; i++) {
      this.somme += canal[i]; this.nombre++; this.position++;
      if (this.position >= this.ratio) {
        this.position -= this.ratio;
        const v = Math.max(-1, Math.min(1, this.somme / this.nombre));
        this.somme = 0; this.nombre = 0;
        this.tampon[this.n++] = v * 32767;
        if (this.n === this.tampon.length) { this.port.postMessage(this.tampon.buffer.slice(0)); this.n = 0; }
      }
    }
    return true;
  }
}
registerProcessor("capture-16k", Capture16k);
`;

class AppelIA {
  constructor(rappels = {}) {
    this.rappels = rappels;
    this.sources = new Set();
    this.termine = false;
  }

  _rappel(nom, ...args) { if (this.rappels[nom]) this.rappels[nom](...args); }

  async demarrer({ clientId, type = "reception", nom = "", casque = false, ticket = "" }) {
    if (!navigator.mediaDevices || !window.AudioWorkletNode) {
      throw new Error("Ce navigateur ne permet pas l'appel vocal. Utilise Chrome, Edge ou Firefox récent.");
    }
    if (!window.isSecureContext) {
      throw new Error("Le micro n'est disponible que sur une adresse en https:// (ou sur localhost).");
    }
    this._rappel("onEtat", "connexion");
    this.flux = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
    });
    this.ctx = new AudioContext();
    await this.ctx.resume();
    const url = URL.createObjectURL(new Blob([CODE_CAPTURE], { type: "application/javascript" }));
    await this.ctx.audioWorklet.addModule(url);

    const source = this.ctx.createMediaStreamSource(this.flux);
    this.capture = new AudioWorkletNode(this.ctx, "capture-16k");
    const muet = this.ctx.createGain(); muet.gain.value = 0;      // garde le module actif sans bruit
    source.connect(this.capture).connect(muet).connect(this.ctx.destination);
    this.capture.port.onmessage = (e) => { if (this.ws && this.ws.readyState === 1) this.ws.send(e.data); };
    this.lecture = this.ctx.currentTime;

    const params = new URLSearchParams({ client_id: clientId, type, nom, casque: casque ? "true" : "false", ticket });
    const proto = location.protocol === "https:" ? "wss" : "ws";
    this.ws = new WebSocket(`${proto}://${location.host}/ws/appel?${params}`);
    this.ws.binaryType = "arraybuffer";
    this.ws.onmessage = (e) => (typeof e.data === "string" ? this._evenement(JSON.parse(e.data)) : this._jouer(e.data));
    this.ws.onclose = () => this._terminer();
    this.ws.onerror = () => this._rappel("onErreur", "Connexion au serveur impossible.");
  }

  _jouer(donnees) {
    const pcm = new Int16Array(donnees);
    const audio = new Float32Array(pcm.length);
    for (let i = 0; i < pcm.length; i++) audio[i] = pcm[i] / 32768;
    const tampon = this.ctx.createBuffer(1, audio.length, 16000);
    tampon.copyToChannel(audio, 0);
    const src = this.ctx.createBufferSource();
    src.buffer = tampon;
    src.connect(this.ctx.destination);
    const debut = Math.max(this.ctx.currentTime + 0.05, this.lecture);
    src.start(debut);
    this.lecture = debut + tampon.duration;
    this.sources.add(src);
    src.onended = () => this.sources.delete(src);
  }

  _taireVoix() {
    for (const s of this.sources) { try { s.stop(); } catch (_) {} }
    this.sources.clear();
    this.lecture = this.ctx ? this.ctx.currentTime : 0;
  }

  _evenement(e) {
    switch (e.type) {
      case "stop": this._taireVoix(); break;
      case "texte": this._rappel("onTexte", e.role, e.texte, !!e.suite); break;
      case "resume": this._rappel("onResume", e.texte, e.duree); break;
      case "rdv": this._rappel("onRdv", e.ok, e.message); break;
      case "note": this._rappel("onNote", e.texte); break;
      case "erreur": this._rappel("onErreur", e.message); break;
      case "fin": break;
      default: this._rappel("onEtat", e.type);   // parle, ecoute, reflexion, analyse
    }
  }

  raccrocher() {
    this._taireVoix();
    if (this.ws && this.ws.readyState === 1) this.ws.send(JSON.stringify({ type: "raccrocher" }));
    else this._terminer();
  }

  _terminer() {
    if (this.termine) return;
    this.termine = true;
    if (this.flux) this.flux.getTracks().forEach((t) => t.stop());
    // laisse finir la dernière phrase avant de fermer le son
    const reste = this.ctx ? Math.max(0, this.lecture - this.ctx.currentTime) : 0;
    setTimeout(() => { if (this.ctx) this.ctx.close(); }, reste * 1000 + 300);
    this._rappel("onFin");
  }
}

window.AppelIA = AppelIA;
