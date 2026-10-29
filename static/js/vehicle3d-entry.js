import * as THREE from '../vendor/three/build/three.module.js';
import { GLTFLoader } from '../vendor/three/examples/jsm/loaders/GLTFLoader.js';
import { OrbitControls } from '../vendor/three/examples/jsm/controls/OrbitControls.js';
import { MeshoptDecoder } from '../vendor/meshoptimizer/meshopt_decoder.mjs';

const createStudioEnvironment = (renderer) => {
    const makeFace = (topColor, bottomColor) => {
        const canvas = document.createElement('canvas');
        canvas.width = 256;
        canvas.height = 256;
        const context = canvas.getContext('2d');
        const gradient = context.createLinearGradient(0, 0, 0, canvas.height);
        gradient.addColorStop(0, topColor);
        gradient.addColorStop(1, bottomColor);
        context.fillStyle = gradient;
        context.fillRect(0, 0, canvas.width, canvas.height);
        return canvas;
    };

    const cubeTexture = new THREE.CubeTexture([
        makeFace('#dff7ff', '#385478'),
        makeFace('#f8fbff', '#4a6384'),
        makeFace('#ffffff', '#b8d7f1'),
        makeFace('#18243a', '#07111f'),
        makeFace('#f4fbff', '#6aaee8'),
        makeFace('#233757', '#07111f'),
    ]);
    cubeTexture.colorSpace = THREE.SRGBColorSpace;
    cubeTexture.needsUpdate = true;

    const pmremGenerator = new THREE.PMREMGenerator(renderer);
    const environment = pmremGenerator.fromCubemap(cubeTexture).texture;
    cubeTexture.dispose();
    pmremGenerator.dispose();
    return environment;
};
const modelSettings = [
    {
        match: 'frontier le',
        rotationY: Math.PI,
    },
    {
        match: 'gfd-65t',
        rotationY: Math.PI,
    },

];
const getModelSettings = (modelUrl, modelKey = '') => {
    const lookup = `${modelKey} ${modelUrl}`.toLowerCase();
    return modelSettings.find((setting) => lookup.includes(setting.match)) || {};
};

const hasRotationSetting = (settings) => (
    typeof settings.rotationX === 'number' ||
    typeof settings.rotationY === 'number' ||
    typeof settings.rotationZ === 'number'
);

const applyModelOrientation = (model, settings) => {
    if (typeof settings.rotationX === 'number') model.rotation.x = settings.rotationX;
    if (typeof settings.rotationY === 'number') model.rotation.y = settings.rotationY;
    if (typeof settings.rotationZ === 'number') model.rotation.z = settings.rotationZ;

    if (hasRotationSetting(settings)) {
        model.updateMatrixWorld(true);
        return;
    }

    model.updateMatrixWorld(true);
    const box = getRobustVehicleBox(model);
    const size = box.getSize(new THREE.Vector3());
    const footprint = Math.max(size.x, size.z) || 1;

    if (size.y > footprint * 1.15) {
        model.rotation.x = -Math.PI / 2;
        model.updateMatrixWorld(true);
    }
};
const getRobustVehicleBox = (model) => {
    model.updateMatrixWorld(true);

    const meshBoxes = [];
    model.traverse((node) => {
        if (!node.isMesh || !node.geometry) return;

        const box = new THREE.Box3().setFromObject(node);
        if (box.isEmpty()) return;

        const size = box.getSize(new THREE.Vector3());
        const center = box.getCenter(new THREE.Vector3());
        const volume = Math.max(size.x * size.y * size.z, 0.0001);
        const diagonal = size.length();

        meshBoxes.push({ node, box, size, center, volume, diagonal });
    });

    if (!meshBoxes.length) {
        return new THREE.Box3().setFromObject(model);
    }

    const sortedX = meshBoxes.map((entry) => entry.center.x).sort((a, b) => a - b);
    const sortedY = meshBoxes.map((entry) => entry.center.y).sort((a, b) => a - b);
    const sortedZ = meshBoxes.map((entry) => entry.center.z).sort((a, b) => a - b);
    const middle = Math.floor(meshBoxes.length / 2);
    const clusterCenter = new THREE.Vector3(sortedX[middle], sortedY[middle], sortedZ[middle]);
    const distances = meshBoxes
        .map((entry) => entry.center.distanceTo(clusterCenter))
        .sort((a, b) => a - b);
    const percentileIndex = Math.min(distances.length - 1, Math.floor(distances.length * 0.9));
    const clusterRadius = Math.max(distances[percentileIndex] * 1.8, 0.35);
    const coreEntries = meshBoxes.filter((entry) => entry.center.distanceTo(clusterCenter) <= clusterRadius);
    const entriesToUse = coreEntries.length >= 3 ? coreEntries : meshBoxes;
    const robustBox = new THREE.Box3();

    entriesToUse.forEach((entry) => {
        robustBox.union(entry.box);
        entry.node.visible = true;
    });

    meshBoxes.forEach((entry) => {
        if (entriesToUse.includes(entry)) return;

        // Algunas piezas importadas de otro GLB llegan lejos del grupo principal.
        // Si entran en el calculo de escala, el vehiculo se ve diminuto o flotando.
        entry.node.visible = false;
    });

    return robustBox;
};
const initVehicle3dViewer = (viewer) => {
    if (!viewer || viewer.dataset.loaded === 'true' || viewer.dataset.initializing === 'true') return;
    const modelUrl = viewer.dataset.modelUrl;
    const modelKey = viewer.dataset.modelKey || '';
    if (!modelUrl) return;
    viewer.dataset.initializing = 'true';
    const shell = viewer.closest('.vehicle-3d-shell') || viewer;
    shell.classList.remove('vehicle-3d-ready');
    shell.classList.add('vehicle-3d-loading');

    const canvas = document.createElement('canvas');
    canvas.className = 'h-full w-full';
    viewer.innerHTML = '';
    viewer.appendChild(canvas);

    const renderer = new THREE.WebGLRenderer({
        alpha: true,
        antialias: true,
        canvas,
    });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, window.matchMedia('(max-width: 767px)').matches ? 1 : 1.5));
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.02;

    const scene = new THREE.Scene();
    scene.environment = createStudioEnvironment(renderer);
    scene.environmentIntensity = 1.45;
    const camera = new THREE.PerspectiveCamera(36, 1, 0.1, 1000);
    camera.position.set(4.2, 2.2, 5.8);

    const controls = new OrbitControls(camera, canvas);
    controls.enableDamping = true;
    controls.enablePan = false;
    controls.enableZoom = false;
    controls.minDistance = 0.8;
    controls.maxDistance = 10;
    controls.autoRotate = true;
    controls.autoRotateSpeed = 0.7;

    scene.add(new THREE.HemisphereLight(0xcfe3f8, 0x18243a, 0.88));

    const keyLight = new THREE.DirectionalLight(0xffffff, 2.9);
    keyLight.position.set(6.2, 7.2, 4.1);
    scene.add(keyLight);

    const fillLight = new THREE.DirectionalLight(0x8fcaff, 0.42);
    fillLight.position.set(-6.5, 2.2, 1.8);
    scene.add(fillLight);

    const rimLight = new THREE.DirectionalLight(0xb9ecff, 2.05);
    rimLight.position.set(-4.2, 5.8, -7.2);
    scene.add(rimLight);

    const lowDetailLight = new THREE.DirectionalLight(0x7fb8ff, 0.55);
    lowDetailLight.position.set(2.4, 1.1, 5.8);
    scene.add(lowDetailLight);

    const loader = new GLTFLoader();
    loader.setMeshoptDecoder(MeshoptDecoder);
    let loadedModel = null;
    let disposed = false;

    const disposeMaterial = (material) => {
        if (!material) return;
        Object.values(material).forEach((value) => {
            if (value?.isTexture) value.dispose();
        });
        material.dispose?.();
    };

    const disposeViewer = () => {
        if (disposed) return;
        disposed = true;
        if (frame !== null) cancelAnimationFrame(frame);
        frame = null;
        loadedModel?.traverse((node) => {
            node.geometry?.dispose?.();
            if (Array.isArray(node.material)) node.material.forEach(disposeMaterial);
            else disposeMaterial(node.material);
        });
        scene.environment?.dispose?.();
        controls.dispose();
        renderer.dispose();
        renderer.forceContextLoss();
    };

    const fitCameraToObject = (object) => {
        const targetFootprintSize = 4.35;
        const cameraDistance = 6.75;

        object.position.set(0, 0, 0);
        object.scale.setScalar(1);
        object.updateMatrixWorld(true);

        const box = getRobustVehicleBox(object);
        const size = box.getSize(new THREE.Vector3());
        const horizontalSize = Math.max(size.x, size.z) || Math.max(size.x, size.y, size.z) || 1;
        const scale = targetFootprintSize / horizontalSize;

        object.scale.setScalar(scale);
        object.updateMatrixWorld(true);

        const scaledBox = getRobustVehicleBox(object);
        const scaledCenter = scaledBox.getCenter(new THREE.Vector3());
        object.position.sub(scaledCenter);
        object.updateMatrixWorld(true);

        const finalBox = getRobustVehicleBox(object);
        const finalSize = finalBox.getSize(new THREE.Vector3());
        const verticalLift = finalSize.y * 0.22;
        const targetHeight = Math.max(0.75, finalSize.y * 0.28);

        object.position.y += verticalLift;
        object.updateMatrixWorld(true);

        camera.position.set(cameraDistance, cameraDistance * 0.5, cameraDistance * 1.12);
        camera.near = cameraDistance / 100;
        camera.far = cameraDistance * 100;
        camera.updateProjectionMatrix();
        controls.target.set(0, targetHeight, 0);
        controls.minDistance = cameraDistance;
        controls.maxDistance = cameraDistance;
        controls.update();

    };

    loader.load(
        modelUrl,
        (gltf) => {
            if (disposed) return;
            const model = gltf.scene;
            loadedModel = model;
            model.traverse((node) => {
                if (node.isMesh) {
                    node.castShadow = true;
                    node.receiveShadow = true;
                }
            });
            const settings = getModelSettings(modelUrl, modelKey);
            applyModelOrientation(model, settings);
            scene.add(model);
            fitCameraToObject(model);
            viewer.dataset.loaded = 'true';
            delete viewer.dataset.initializing;
            requestAnimationFrame(() => {
                shell.classList.remove('vehicle-3d-loading');
                shell.classList.add('vehicle-3d-ready');
            });
        },
        undefined,
        (error) => {
            console.error('No se pudo cargar el modelo 3D:', modelUrl, error);
            viewer.dataset.loadError = error?.message || String(error);
            delete viewer.dataset.initializing;
            shell.classList.remove('vehicle-3d-loading');
            viewer.innerHTML = '<div class="flex h-full items-center justify-center rounded-xl border border-dashed border-slate-300 bg-white/80 p-5 text-center text-sm font-black text-slate-500">No se pudo cargar el modelo 3D.</div>';
        }
    );

    let previousWidth = 0, previousHeight = 0;
    const resize = () => {
        const width = Math.max(viewer.clientWidth, 1);
        const height = Math.max(viewer.clientHeight, 1);
        if (width === previousWidth && height === previousHeight) return;
        previousWidth = width; previousHeight = height;
        renderer.setSize(width, height, false);
        camera.aspect = width / height;
        camera.fov = THREE.MathUtils.radToDeg(2 * Math.atan(Math.tan(THREE.MathUtils.degToRad(36 / 2)) / Math.min(camera.aspect, 1)));
        camera.updateProjectionMatrix();
    };

    const slide = viewer.closest('[data-vehicle-carousel-slide]');
    let frame = null, lastFrame = 0;
    let navigatingAway = false;
    const visible = () => !navigatingAway && !document.hidden && viewer.isConnected && (!slide || slide.classList.contains('is-active'));
    const animate = (time) => {
        frame = null;
        if (!visible()) return;
        if (time - lastFrame >= 1000 / 30) {
            lastFrame = time;
            resize();
            controls.update();
            renderer.render(scene, camera);
        }
        frame = requestAnimationFrame(animate);
    };
    const refresh = () => {
        if (visible() && frame === null) frame = requestAnimationFrame(animate);
        else if (!visible() && frame !== null) { cancelAnimationFrame(frame); frame = null; }
    };
    if (slide) new MutationObserver(refresh).observe(slide, {attributes: true, attributeFilter: ['class']});
    document.addEventListener('visibilitychange', refresh);
    window.addEventListener('vehicle3d:pause', () => { navigatingAway = true; refresh(); });
    window.addEventListener('pageshow', () => { navigatingAway = false; refresh(); });
    window.addEventListener('pagehide', disposeViewer, { once: true });
    refresh();
};

window.vehicle3dModuleLoaded = true;
window.initVehicle3dViewer = initVehicle3dViewer;

const shouldInitImmediately = (viewer) => {
    const slide = viewer.closest('[data-vehicle-carousel-slide]');
    if (!slide) return true;

    const activeSlide = document.querySelector('[data-vehicle-carousel-slide].is-active');
    const firstSlide = document.querySelector('[data-vehicle-carousel-slide]');
    return slide.classList.contains('is-active') || (!activeSlide && slide === firstSlide);
};

requestAnimationFrame(() => {
    document.querySelectorAll('[data-vehicle3d]').forEach((viewer) => {
        if (shouldInitImmediately(viewer)) {
            initVehicle3dViewer(viewer);
        }
    });
    window.dispatchEvent(new CustomEvent('vehicle3d:ready'));
});
