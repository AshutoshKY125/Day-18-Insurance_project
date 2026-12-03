import { useCallback, useEffect, useRef, useState } from 'react';

import { Alert } from './Alert.jsx';
import { Button } from './Button.jsx';
import styles from './WebcamCapture.module.css';

const JPEG_QUALITY = 0.92;
const MAX_SIDE = 1280;

/**
 * Live camera preview with a "Take photo" button. The frame is drawn onto a canvas and
 * returned as a JPEG Blob. The camera is switched off when the component unmounts, so the
 * camera light does not stay on.
 *
 * The preview is mirrored (it feels natural, like a mirror) but the captured photo is not,
 * so text and gestures appear the right way round to the checker.
 *
 * @param {{ onCapture: (photo: Blob) => void, disabled?: boolean }} props
 */
export function WebcamCapture({ onCapture, disabled = false }) {
  const video = useRef(null);
  const stream = useRef(null);
  const [state, setState] = useState('starting'); // starting | live | error
  const [error, setError] = useState(null);

  const stop = useCallback(() => {
    stream.current?.getTracks().forEach((track) => track.stop());
    stream.current = null;
  }, []);

  useEffect(() => {
    let cancelled = false;
    async function start() {
      if (!navigator.mediaDevices?.getUserMedia) {
        setState('error');
        setError('This browser cannot use a camera. Try Chrome, Edge or Safari on a phone.');
        return;
      }
      try {
        const media = await navigator.mediaDevices.getUserMedia({
          video: { facingMode: 'user', width: { ideal: 1280 }, height: { ideal: 720 } },
          audio: false,
        });
        if (cancelled) {
          media.getTracks().forEach((track) => track.stop());
          return;
        }
        stream.current = media;
        if (video.current) video.current.srcObject = media;
        setState('live');
      } catch (err) {
        setState('error');
        setError(
          err?.name === 'NotAllowedError'
            ? 'Camera permission was refused. Allow the camera in your browser settings and reload.'
            : 'No camera could be started. Check that one is connected and not used by another app.',
        );
      }
    }
    start();
    return () => {
      cancelled = true;
      stop();
    };
  }, [stop]);

  function capture() {
    const v = video.current;
    if (!v || !v.videoWidth) return;
    const scale = Math.min(1, MAX_SIDE / Math.max(v.videoWidth, v.videoHeight));
    const canvas = document.createElement('canvas');
    canvas.width = Math.round(v.videoWidth * scale);
    canvas.height = Math.round(v.videoHeight * scale);
    canvas.getContext('2d').drawImage(v, 0, 0, canvas.width, canvas.height);
    canvas.toBlob((blob) => blob && onCapture(blob), 'image/jpeg', JPEG_QUALITY);
  }

  if (state === 'error') {
    return (
      <Alert tone="danger" title="Camera not available">
        {error}
      </Alert>
    );
  }
  return (
    <div className={styles.wrap}>
      <video
        ref={video}
        className={styles.video}
        autoPlay
        playsInline
        muted
        aria-label="Live camera preview"
      />
      <Button onClick={capture} disabled={disabled || state !== 'live'}>
        {state === 'live' ? 'Take photo' : 'Starting camera…'}
      </Button>
    </div>
  );
}
