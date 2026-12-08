import streamlit as st


# =========================================================
# Camera HTML
# =========================================================

_CAMERA_HTML = """
<div id="fitvision-camera-shell">

    <video
        id="fitvision-camera"
        autoplay
        muted
        playsinline>
    </video>

    <canvas
        id="fitvision-overlay">
    </canvas>

    <div id="fitvision-camera-status">
        STARTING CAMERA
    </div>

    <div id="fitvision-camera-error">
    </div>

</div>
"""


# =========================================================
# Camera CSS
# =========================================================

_CAMERA_CSS = """
#fitvision-camera-shell {
    position: relative;

    width: 100%;
    max-width: 760px;

    margin: 0 auto;

    overflow: hidden;

    border-radius: 18px;

    background: #050505;

    aspect-ratio: 4 / 3;
}

#fitvision-camera,
#fitvision-overlay {
    position: absolute;

    inset: 0;

    width: 100%;
    height: 100%;

    display: block;

    object-fit: cover;

    transform: scaleX(-1);
}

#fitvision-camera {
    z-index: 1;

    background: #050505;
}

#fitvision-overlay {
    z-index: 2;

    background: transparent;

    pointer-events: none;
}

#fitvision-overlay {
    pointer-events: none;
}

#fitvision-camera-status {
    position: absolute;

    top: 14px;
    left: 14px;

    z-index: 10;

    padding: 8px 12px;

    border-radius: 999px;

    background: rgba(0, 0, 0, 0.65);

    color: white;

    font-family:
        Inter,
        Arial,
        sans-serif;

    font-size: 12px;

    letter-spacing: 0.04em;
}

#fitvision-camera-error {
    position: absolute;

    left: 14px;
    right: 14px;
    bottom: 14px;

    z-index: 10;

    display: none;

    padding: 10px 12px;

    border-radius: 10px;

    background: rgba(80, 0, 0, 0.85);

    color: #ffb4b4;

    font-family:
        Inter,
        Arial,
        sans-serif;

    font-size: 12px;
}
"""


# =========================================================
# Browser-side MediaPipe
# =========================================================

_CAMERA_JS = """
import {
    FilesetResolver,
    PoseLandmarker,
    DrawingUtils,
} from "https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@1.0.1/+esm";


export default function(component) {

    const {
        parentElement,
        setStateValue,
        data,
    } = component;

    function getVoiceManager() {
        if (!window.__fitvisionVoice) {
            const synth = typeof window !== "undefined" ? window.speechSynthesis : null;
            const mgr = {
                enabled: true,
                exerciseType: "",
                activeCue: null,
                queue: [],
                spokenIds: new Set(),
                selectedVoice: null,
                pickVoice() {
                    if (!synth || typeof synth.getVoices !== "function") return null;
                    const voices = synth.getVoices() || [];
                    if (!voices.length) return null;
                    const preferred =
                        voices.find(v => /en[-_]?(US|GB|AU|IN)/i.test(v.lang) && /natural|google|samantha|daniel|aria|jenny|mark/i.test(v.name)) ||
                        voices.find(v => /^en/i.test(v.lang)) ||
                        voices[0];
                    this.selectedVoice = preferred || null;
                    return this.selectedVoice;
                },
                stopAudioTags() {
                    try {
                        document.querySelectorAll("audio").forEach(a => {
                            try { a.pause(); } catch (_e) {}
                        });
                    } catch (_e) {}
                },
                clear(cancelCurrent = true) {
                    this.queue = [];
                    if (cancelCurrent) {
                        this.activeCue = null;
                        if (synth) {
                            try { synth.cancel(); } catch (_e) {}
                        }
                    }
                },
                setExercise(nextExercise) {
                    const normalized = String(nextExercise || "");
                    if (this.exerciseType && normalized && this.exerciseType !== normalized) {
                        this.clear(true);
                    }
                    this.exerciseType = normalized;
                },
                setEnabled(flag) {
                    const next = Boolean(flag);
                    if (!next && this.enabled) {
                        this.clear(true);
                    }
                    this.enabled = next;
                },
                pump() {
                    if (!this.enabled || !synth || this.activeCue || !this.queue.length) return;
                    this.queue.sort((a, b) => (b.priority - a.priority) || (a.id - b.id));
                    const nextCue = this.queue.shift();
                    if (!nextCue || !nextCue.text) return;

                    this.stopAudioTags();
                    this.activeCue = nextCue;
                    try {
                        const utter = new SpeechSynthesisUtterance(nextCue.text);
                        const voice = this.selectedVoice || this.pickVoice();
                        if (voice) utter.voice = voice;
                        utter.lang = (voice && voice.lang) || "en-US";
                        utter.rate = 1.02;
                        utter.pitch = 1.0;
                        utter.onend = () => {
                            if (this.activeCue && this.activeCue.id === nextCue.id) {
                                this.activeCue = null;
                            }
                            this.pump();
                        };
                        utter.onerror = () => {
                            if (this.activeCue && this.activeCue.id === nextCue.id) {
                                this.activeCue = null;
                            }
                            this.pump();
                        };
                        synth.speak(utter);
                    } catch (_err) {
                        this.activeCue = null;
                    }
                },
                enqueue(cue) {
                    if (!this.enabled || !cue || !cue.id || !cue.text) return;
                    if (this.spokenIds.has(cue.id)) return;
                    this.spokenIds.add(cue.id);
                    if (this.spokenIds.size > 300) {
                        const oldest = this.spokenIds.values().next().value;
                        this.spokenIds.delete(oldest);
                    }
                    if (cue.clear_queue) {
                        this.queue = [];
                    }
                    if (cue.priority >= 3) {
                        // Critical form corrections drop pending encouragement lines.
                        this.queue = this.queue.filter(q => q.priority >= 2);
                    }
                    if (cue.interrupt && this.activeCue && cue.priority >= this.activeCue.priority) {
                        this.activeCue = null;
                        if (synth) {
                            try { synth.cancel(); } catch (_e) {}
                        }
                    }
                    if (!this.queue.some(q => q.text === cue.text)) {
                        this.queue.push(cue);
                    }
                    this.pump();
                },
            };
            if (synth && typeof synth.addEventListener === "function") {
                try { synth.addEventListener("voiceschanged", () => mgr.pickVoice()); } catch (_e) {}
            }
            window.__fitvisionVoice = mgr;
        }
        return window.__fitvisionVoice;
    }

    const streams = (window.__fitvisionActiveStreams ??= new Set());
    const controllers = (window.__fitvisionControllers ??= new Set());

    function releaseStreamTracks(targetStream, targetVideo) {
        try {
            if (targetVideo) {
                try { targetVideo.pause(); } catch (_e) {}
                const vStream = targetVideo.srcObject;
                if (vStream && typeof vStream.getTracks === "function") {
                    vStream.getTracks().forEach(t => {
                        try { t.stop(); } catch (_e) {}
                    });
                }
                targetVideo.srcObject = null;
            }
        } catch (_e) {}
        try {
            if (targetStream && typeof targetStream.getTracks === "function") {
                targetStream.getTracks().forEach(t => {
                    try { t.stop(); } catch (_e) {}
                });
            }
        } catch (_e) {}
    }

    if (!window.__fitvisionStopAllCameras) {
        window.__fitvisionStopAllCameras = () => {
            try { getVoiceManager().clear(true); } catch (_e) {}
            controllers.forEach(c => {
                try { c.stop(true); } catch (_e) {}
            });
            streams.forEach(s => releaseStreamTracks(s, null));
            streams.clear();
            try {
                document.querySelectorAll("video#fitvision-camera, video").forEach(v => {
                    if (v && v.srcObject) releaseStreamTracks(null, v);
                });
            } catch (_e) {}
            return 0;
        };
    }

    const voiceMgr = getVoiceManager();
    voiceMgr.setExercise(data && data.exercise_type);
    voiceMgr.setEnabled(data ? data.voice_enabled !== false : true);
    if (data && (data.paused || data.stopping)) {
        voiceMgr.clear(true);
    } else if (data && data.voice_command) {
        voiceMgr.enqueue(data.voice_command);
    }

    const instances = (window.__fitvisionCamInstances ??= new WeakMap());
    const existing = instances.get(parentElement);

    if (existing) {
        existing.setStateValue = setStateValue;
        existing.inferenceIntervalMs = Number(
            (data && data.inference_interval_ms) || existing.inferenceIntervalMs || 250
        );
        existing.paused = Boolean(data && data.paused);
        if (data && data.stopping) {
            existing.stop(false);
        } else if (existing.paused) {
            existing.setStatus("PAUSED");
        } else if (existing.cameraReady && existing.modelReady && !existing.stopping) {
            existing.setStatus("AI GYM LIVE");
        }
        return () => {
            window.setTimeout(() => {
                if (!parentElement.isConnected && instances.get(parentElement) === existing) {
                    existing.stop(true);
                    instances.delete(parentElement);
                }
            }, 40);
        };
    }

    // A stop request can arrive after the camera component has already been
    // unmounted/recreated. Acknowledge it without ever opening a new camera.
    if (data && data.stopping) {
        try { voiceMgr.clear(true); } catch (_e) {}
        try {
            setStateValue("packet", {
                camera_active: false,
                camera_stopped: true,
                active_tracks: 0,
                landmark_frames: [],
                timestamp_ms: performance.now(),
            });
        } catch (_e) {}
        return () => {};
    }


    const video =
        parentElement.querySelector(
            "#fitvision-camera"
        );


    const overlay =
        parentElement.querySelector(
            "#fitvision-overlay"
        );


    const status =
        parentElement.querySelector(
            "#fitvision-camera-status"
        );


    const errorBox =
        parentElement.querySelector(
            "#fitvision-camera-error"
        );


    const ctx =
        overlay.getContext(
            "2d"
        );


    const controller = {
        setStateValue,
        inferenceIntervalMs: Number((data && data.inference_interval_ms) || 250),
        paused: Boolean(data && data.paused),
        stopping: Boolean(data && data.stopping),
        stopped: false,
        cameraReady: false,
        modelReady: false,
        running: false,
        setStatus(msg) {
            if (status) status.textContent = msg;
        },
        stop: (skipHandshake = false) => stopCameraImmediately(skipHandshake),
    };
    instances.set(parentElement, controller);
    controllers.add(controller);


    let stream = null;

    let poseLandmarker = null;

    let drawingUtils = null;

    let running = false;

    let cameraReady = false;

    let modelReady = false;

    let rafId = null;

    let lastInferenceTime = 0;

    let lastBackendSendTime = 0;

    let lastHadFramesSent = false;

    let lastSentCameraActive = null;

    const backendSendIntervalMs = 450;

    let pendingLandmarkFrames = [];

    // =====================================================
    // Immediate idempotent camera + track release
    // =====================================================

    function stopCameraImmediately(skipHandshake = false) {
        controller.stopping = true;
        running = false;
        cameraReady = false;
        modelReady = false;
        controller.running = false;
        controller.cameraReady = false;
        controller.modelReady = false;

        if (rafId !== null) {
            try { cancelAnimationFrame(rafId); } catch (_e) {}
            rafId = null;
        }

        // Preserve the final browser-buffered frames so a just-completed rep is
        // not lost when the user ends the session between backend packet sends.
        const finalLandmarkFrames = pendingLandmarkFrames.slice();
        pendingLandmarkFrames = [];
        try { getVoiceManager().clear(true); } catch (_e) {}

        window.removeEventListener("pagehide", onPageHide);

        // Immediately release actual browser MediaStream tracks (turns off webcam LED synchronously)
        releaseStreamTracks(stream, video);
        if (stream) {
            streams.delete(stream);
            stream = null;
        }
        streams.forEach(s => {
            if (s && typeof s.getTracks === "function") {
                const allEnded = s.getTracks().every(t => t.readyState === "ended");
                if (allEnded) streams.delete(s);
            }
        });
        controllers.delete(controller);

        if (!controller.stopped && !skipHandshake && typeof controller.setStateValue === "function") {
            try {
                controller.setStateValue("packet", {
                    camera_active: false,
                    camera_stopped: true,
                    active_tracks: 0,
                    landmark_frames: finalLandmarkFrames,
                    timestamp_ms: performance.now(),
                });
            } catch (_e) {}
        }
        controller.stopped = true;
        controller.setStatus("STOPPED");
        drawingUtils = null;
        clearOverlay();

        // Defer slow MediaPipe WASM/WebGL destruction so click/navigation handlers never freeze
        const landmarkerToClose = poseLandmarker;
        poseLandmarker = null;
        if (landmarkerToClose && typeof landmarkerToClose.close === "function") {
            window.setTimeout(() => {
                try { landmarkerToClose.close(); } catch (_err) {}
            }, 25);
        }
    }

    function onPageHide() {
        stopCameraImmediately(true);
    }


    window.addEventListener("pagehide", onPageHide);


    // =====================================================
    // MediaPipe assets
    // =====================================================

    const WASM_URL =
        "https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@1.0.1/wasm";


    const MODEL_URL =
        "https://storage.googleapis.com/mediapipe-models/" +
        "pose_landmarker/pose_landmarker_lite/" +
        "float16/1/pose_landmarker_lite.task";


    // =====================================================
    // Helpers
    // =====================================================

    function setStatus(message) {

        status.textContent =
            message;
    }


    function showError(message) {

        console.error(
            "FitVision camera:",
            message
        );


        errorBox.style.display =
            "block";

        errorBox.textContent =
            message;

        setStatus(
            "CAMERA ERROR"
        );


        controller.setStateValue(
            "packet",
            {
                camera_active: false,
                pose_detected: false,
                landmarks: null,
                error: String(message),
            }
        );
    }


    function resizeOverlay() {

        if (
            !video.videoWidth ||
            !video.videoHeight
        ) {
            return;
        }


        if (
            overlay.width !==
            video.videoWidth
        ) {

            overlay.width =
                video.videoWidth;
        }


        if (
            overlay.height !==
            video.videoHeight
        ) {

            overlay.height =
                video.videoHeight;
        }
    }


    function clearOverlay() {

        resizeOverlay();

        ctx.clearRect(
            0,
            0,
            overlay.width,
            overlay.height
        );
    }


    function drawPose(landmarks) {

        resizeOverlay();

        ctx.clearRect(
            0,
            0,
            overlay.width,
            overlay.height
        );


        if (
            !landmarks ||
            !landmarks.length
        ) {
            return;
        }


        if (!drawingUtils) {

            drawingUtils =
                new DrawingUtils(
                    ctx
                );
        }


        drawingUtils.drawConnectors(
            landmarks,

            PoseLandmarker.POSE_CONNECTIONS,

            {
                color:
                    "#00ff88",

                lineWidth:
                    4,
            }
        );


        drawingUtils.drawLandmarks(
            landmarks,

            {
                radius:
                    4,

                color:
                    "#3b82f6",

                fillColor:
                    "#3b82f6",
            }
        );
    }


    function roundCoord(value) {
        return Math.round(Number(value || 0) * 10000) / 10000;
    }

    function serializeLandmarks(
        landmarks
    ) {
        // Send compact (x, y, visibility) tuples rounded to 4 decimals:
        // detectors never consume z or presence, cutting payload size by >60%.
        return landmarks.map(
            landmark => ({
                x: roundCoord(landmark.x),
                y: roundCoord(landmark.y),
                visibility: roundCoord(landmark.visibility),
            })
        );
    }


    function sendPacket() {

        if (!running || controller.paused || controller.stopping) {
            return;
        }

        const now =
            performance.now();

        const frames =
            pendingLandmarkFrames;

        const cameraStateChanged = lastSentCameraActive !== cameraReady;

        // Do not emit no-op state pings when paused or when zero new landmark frames
        // were captured and cameraReady is unchanged (prevents periodic Streamlit dim/flicker).
        if (!frames.length && !cameraStateChanged) {
            return;
        }

        if (
            !cameraStateChanged &&
            (now - lastBackendSendTime) < backendSendIntervalMs
        ) {
            return;
        }

        lastBackendSendTime =
            now;

        lastSentCameraActive = cameraReady;
        lastHadFramesSent = frames.length > 0;
        pendingLandmarkFrames = [];

        controller.setStateValue(
            "packet",
            {
                camera_active:
                    cameraReady,

                landmark_frames:
                    frames,

                timestamp_ms:
                    now,
            }
        );
    }


    // =====================================================
    // Camera
    // =====================================================

    async function initializeCamera() {

        if (controller.stopping || controller.stopped) {
            return;
        }

        setStatus(
            "REQUESTING CAMERA"
        );


        const acquiredStream =
            await navigator
                .mediaDevices
                .getUserMedia({

                    video: {

                        width: {
                            ideal: 640,
                            max: 640,
                        },

                        height: {
                            ideal: 480,
                            max: 480,
                        },

                        frameRate: {
                            ideal: 30,
                            max: 30,
                        },

                        facingMode:
                            "user",
                    },

                    audio: false,
                });

        // If user clicked End Workout while permission/camera prompt was pending, stop immediately!
        if (controller.stopping || controller.stopped || !parentElement.isConnected) {
            releaseStreamTracks(acquiredStream, null);
            return;
        }

        stream = acquiredStream;
        streams.add(stream);
        video.srcObject = stream;

        await video.play();

        if (controller.stopping || controller.stopped) {
            stopCameraImmediately(true);
            return;
        }

        cameraReady = true;
        controller.cameraReady = true;

        controller.setStateValue(
            "packet",
            {
                camera_active: true,
                camera_stopped: false,
                landmark_frames: [],
            }
        );
    }


    // =====================================================
    // MediaPipe initialization
    // =====================================================

    async function initializePose() {

        setStatus(
            "LOADING AI"
        );


        const vision =
            await FilesetResolver
                .forVisionTasks(
                    WASM_URL
                );


        try {

            poseLandmarker =
                await PoseLandmarker
                    .createFromOptions(
                        vision,
                        {

                            baseOptions: {

                                modelAssetPath:
                                    MODEL_URL,

                                delegate:
                                    "GPU",
                            },

                            runningMode:
                                "VIDEO",

                            numPoses:
                                1,

                            minPoseDetectionConfidence:
                                0.7,

                            minPosePresenceConfidence:
                                0.7,

                            minTrackingConfidence:
                                0.7,

                            outputSegmentationMasks:
                                false,
                        }
                    );


        } catch (gpuError) {

            console.warn(
                "GPU delegate failed. Falling back to CPU.",
                gpuError
            );


            poseLandmarker =
                await PoseLandmarker
                    .createFromOptions(
                        vision,
                        {

                            baseOptions: {

                                modelAssetPath:
                                    MODEL_URL,

                                delegate:
                                    "CPU",
                            },

                            runningMode:
                                "VIDEO",

                            numPoses:
                                1,

                            minPoseDetectionConfidence:
                                0.7,

                            minPosePresenceConfidence:
                                0.7,

                            minTrackingConfidence:
                                0.7,

                            outputSegmentationMasks:
                                false,
                        }
                    );
        }


        modelReady =
            true;
        controller.modelReady =
            true;
    }

    function setPausedOverlay() {
        clearOverlay();
        setStatus("PAUSED");
    }


    // =====================================================
    // Inference loop
    // =====================================================

    function processFrame(
        timestamp
    ) {

        if (!running || controller.stopping || controller.stopped) {
            rafId = null;
            return;
        }

        if (controller.paused) {
            setPausedOverlay();
            rafId = requestAnimationFrame(processFrame);
            return;
        }


        const enoughTimePassed =
            (
                timestamp -
                lastInferenceTime
            ) >=
            controller.inferenceIntervalMs;


        if (
            cameraReady &&
            modelReady &&
            video.readyState >= 2 &&
            enoughTimePassed
        ) {

            lastInferenceTime =
                timestamp;


            try {

                setStatus("AI GYM LIVE");

                const result =
                    poseLandmarker
                        .detectForVideo(
                            video,
                            timestamp
                        );


                let landmarks =
                    null;


                if (
                    result &&
                    result.landmarks &&
                    result.landmarks.length
                ) {

                    landmarks =
                        result.landmarks[0];
                }


                drawPose(
                    landmarks
                );

                const serialized =
                    landmarks
                        ? serializeLandmarks(landmarks)
                        : null;

                // Avoid stacking duplicate null frames when nobody is in view.
                const lastFrame =
                    pendingLandmarkFrames.length > 0
                        ? pendingLandmarkFrames[
                            pendingLandmarkFrames.length - 1
                        ]
                        : null;

                if (
                    serialized !== null ||
                    lastFrame === null ||
                    lastFrame.landmarks !== null
                ) {
                    pendingLandmarkFrames.push({
                        landmarks: serialized,
                        timestamp_ms: Math.round(timestamp),
                    });
                }

                sendPacket();


            } catch (error) {

                console.error(
                    "Pose inference error:",
                    error
                );
            }
        }


        if (!controller.stopping && !controller.stopped) {
            rafId = requestAnimationFrame(
                processFrame
            );
        }
    }


    // =====================================================
    // Start
    // =====================================================

    async function start() {

        try {

            await initializeCamera();
            if (controller.stopping || controller.stopped) {
                return;
            }

            await initializePose();
            if (controller.stopping || controller.stopped || !parentElement.isConnected) {
                stopCameraImmediately(true);
                return;
            }

            running = true;
            controller.running = true;

            setStatus(
                controller.paused ? "PAUSED" : "AI GYM LIVE"
            );

            rafId = requestAnimationFrame(
                processFrame
            );

        } catch (error) {

            showError(
                error?.message ||
                String(error)
            );
        }
    }


    // =====================================================
    // Start once
    // =====================================================

    start();


    // =====================================================
    // Cleanup only when truly unmounted from DOM
    // =====================================================

    return () => {
        window.setTimeout(() => {
            if (!parentElement.isConnected && instances.get(parentElement) === controller) {
                stopCameraImmediately(true);
                instances.delete(parentElement);
            }
        }, 40);
    };
}
"""


# =========================================================
# Register Components v2
# =========================================================

_fitvision_camera = st.components.v2.component(
    name="fitvision_local_camera_v2",
    html=_CAMERA_HTML,
    css=_CAMERA_CSS,
    js=_CAMERA_JS,
    isolate_styles=True,
)


# =========================================================
# Public API
# =========================================================

def render_local_camera(
    *,
    exercise_type: str,
    key: str,
    inference_interval_ms: int = 250,
    paused: bool = False,
    stopping: bool = False,
    voice_enabled: bool = True,
    voice_command: dict | None = None,
):

    result = _fitvision_camera(
        key=key,

        data={
            "exercise_type": exercise_type,
            "inference_interval_ms": (
                inference_interval_ms
            ),
            "paused": bool(paused),
            "stopping": bool(stopping),
            "voice_enabled": bool(voice_enabled),
            "voice_command": voice_command,
        },

        default={
            "packet": {
                "camera_active": False,
                "pose_detected": False,
                "landmarks": None,
            }
        },

        on_packet_change=lambda: None,
    )


    packet = getattr(
        result,
        "packet",
        None,
    )


    return packet