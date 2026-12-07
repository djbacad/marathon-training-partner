import { api } from './types';

export function chooseFiles(accept: string, multiple = true): Promise<File[]> {
  return new Promise((resolve) => {
    const input = document.createElement('input');
    input.type = 'file';
    input.accept = accept;
    input.multiple = multiple;
    input.hidden = true;
    document.body.appendChild(input);
    const finish = () => {
      const files = Array.from(input.files || []);
      input.remove();
      resolve(files);
    };
    input.onchange = finish;
    input.oncancel = finish;
    input.click();
  });
}

interface Recognition {
  lang: string;
  interimResults: boolean;
  start: () => void;
  stop: () => void;
  onresult: ((event: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
  onerror: ((event: { error: string }) => void) | null;
  onend: (() => void) | null;
}

export async function dictate(signal: AbortSignal, serverAvailable: boolean): Promise<string> {
  const browser = window as Window & {
    SpeechRecognition?: new () => Recognition;
    webkitSpeechRecognition?: new () => Recognition;
  };
  const Native = browser.SpeechRecognition || browser.webkitSpeechRecognition;
  if (Native && (!serverAvailable || !navigator.mediaDevices?.getUserMedia || !window.MediaRecorder)) {
    return new Promise((resolve, reject) => {
      if (signal.aborted) {
        resolve('');
        return;
      }
      const recognition = new Native();
      let text = '';
      recognition.lang = navigator.language;
      recognition.interimResults = true;
      const stop = () => recognition.stop();
      recognition.onresult = (e) => {
        text = Array.from(e.results)
          .map((r) => r[0]?.transcript || '')
          .join(' ');
      };
      recognition.onerror = (e) => {
        if (e.error !== 'aborted' && e.error !== 'no-speech')
          reject(new Error('Dictation could not start (' + e.error + ').'));
      };
      recognition.onend = () => {
        signal.removeEventListener('abort', stop);
        resolve(text);
      };
      signal.addEventListener('abort', stop, { once: true });
      recognition.start();
    });
  }
  if (!serverAvailable || !navigator.mediaDevices?.getUserMedia || !window.MediaRecorder)
    throw new Error(
      'Dictation requires browser speech recognition or a configured OpenAI transcription key.',
    );
  const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  if (signal.aborted) {
    stream.getTracks().forEach((t) => t.stop());
    return '';
  }
  return new Promise((resolve, reject) => {
    const recorder = new MediaRecorder(stream);
    const chunks: BlobPart[] = [];
    const stop = () => {
      if (recorder.state !== 'inactive') recorder.stop();
    };
    const timer = window.setTimeout(stop, 30000);
    recorder.ondataavailable = (e) => {
      if (e.data.size) chunks.push(e.data);
    };
    recorder.onstop = async () => {
      clearTimeout(timer);
      stream.getTracks().forEach((t) => t.stop());
      signal.removeEventListener('abort', stop);
      try {
        const mime = recorder.mimeType || 'audio/webm';
        const data = new FormData();
        data.append(
          'file',
          new Blob(chunks, { type: mime }),
          'voice.' + (mime.includes('mp4') ? 'm4a' : 'webm'),
        );
        resolve((await api<{ text: string }>('transcribe', { method: 'POST', body: data })).text);
      } catch (e) {
        reject(e);
      }
    };
    recorder.onerror = () => {
      stop();
      reject(new Error('The microphone recording failed.'));
    };
    signal.addEventListener('abort', stop, { once: true });
    recorder.start();
  });
}
