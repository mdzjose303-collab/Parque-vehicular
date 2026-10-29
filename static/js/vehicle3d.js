import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';

const viewers = document.querySelectorAll('[data-vehicle3d]');
window.vehicle3dModuleLoaded = true;

viewers.forEach((viewer) => {
    const modelUrl = viewer.dataset.modelUrl;
    if (!modelUrl) return;

    const canvas = document.createElement('canvas');
    canvas.className = 'h-full w-full';
    viewer.innerHTML = '';
    viewer.appendChild(canvas);

    const renderer = new THREE.WebGLRenderer({
        alpha: true,
        antialias: true,
        canvas,
    });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.outputColorSpace = THREE.SRGBColorSpace;

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(36, 1, 0.1, 1000);
    camera.position.set(4.2, 2.2, 5.8);

    const controls = new OrbitControls(camera, canvas);
    controls.enableDamping = true;
    controls.enablePan = false;
    controls.minDistance = 2.2;
    controls.maxDistance = 10;
    controls.autoRotate = true;
    controls.autoRotateSpeed = 0.7;

    scene.add(new THREE.HemisphereLight(0xffffff, 0x31415f, 2.4));

    const keyLight = new THREE.DirectionalLight(0xffffff, 2.8);
    keyLight.position.set(5, 7, 4);
    scene.add(keyLight);

    const fillLight = new THREE.DirectionalLight(0x8fd8ff, 1.3);
    fillLight.position.set(-4, 2, -3);
    scene.add(fillLight);

    const loader = new GLTFLoader();
    let model = null;

    const fitCameraToObject = (object) => {
        const box = new THREE.Box3().setFromObject(object);
        const size = box.getSize(new THREE.Vector3());
        const center = box.getCenter(new THREE.Vector3());
        const maxSize = Math.max(size.x, size.y, size.z) || 1;
        const distance = maxSize * 1.55;

        object.position.sub(center);
        camera.position.set(distance, distance * 0.55, distance * 1.15);
        camera.near = distance / 100;
        camera.far = distance * 100;
        camera.updateProjectionMatrix();
        controls.target.set(0, 0, 0);
        controls.update();
    };

    loader.load(
        modelUrl,
        (gltf) => {
            model = gltf.scene;
            model.traverse((node) => {
                if (node.isMesh) {
                    node.castShadow = true;
                    node.receiveShadow = true;
                }
            });
            scene.add(model);
            fitCameraToObject(model);
            viewer.dataset.loaded = 'true';
        },
        undefined,
        () => {
            viewer.innerHTML = '<div class="flex h-full items-center justify-center rounded-xl border border-dashed border-slate-300 bg-white/80 p-5 text-center text-sm font-black text-slate-500">No se pudo cargar el modelo 3D.</div>';
        }
    );

    const resize = () => {
        const width = Math.max(viewer.clientWidth, 1);
        const height = Math.max(viewer.clientHeight, 1);
        renderer.setSize(width, height, false);
        camera.aspect = width / height;
        camera.updateProjectionMatrix();
    };

    const animate = () => {
        resize();
        controls.update();
        renderer.render(scene, camera);
        requestAnimationFrame(animate);
    };

    animate();
});
