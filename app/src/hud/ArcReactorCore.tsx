import React, { useMemo, useRef } from "react";
import { Canvas, useFrame } from "@react-three/fiber";
import { EffectComposer, Bloom } from "@react-three/postprocessing";
import * as THREE from "three";
import type { PipelineStateName } from "../lib/protocol";

interface CoreProps {
  pipelineState: PipelineStateName;
  micLevel: number;
  ttsLevel: number;
  paused?: boolean;
  size?: number;
}

const CORE_VERT = /* glsl */ `
  varying vec3 vNormal;
  varying vec3 vPos;
  uniform float uTime;
  uniform float uEnergy;
  void main() {
    vNormal = normalize(normalMatrix * normal);
    vPos = position;
    float pulse = 1.0 + uEnergy * 0.14 * sin(uTime * 8.0 + position.y * 4.0);
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position * pulse, 1.0);
  }
`;

const CORE_FRAG = /* glsl */ `
  varying vec3 vNormal;
  varying vec3 vPos;
  uniform float uTime;
  uniform float uEnergy;
  uniform vec3 uColor;
  uniform vec3 uAccent;
  void main() {
    float fresnel = pow(1.0 - abs(dot(vNormal, vec3(0.0, 0.0, 1.0))), 2.1);
    float wave = 0.5 + 0.5 * sin(vPos.x * 5.0 + uTime * 3.0) * cos(vPos.y * 5.0 - uTime * 2.4);
    vec3 col = mix(uColor, uAccent, fresnel * 0.75 + wave * 0.25);
    float alpha = 0.65 + fresnel * 0.35 + uEnergy * 0.2;
    gl_FragColor = vec4(col * (1.2 + uEnergy * 1.4), clamp(alpha, 0.0, 1.0));
  }
`;

function ReactorScene({
  pipelineState,
  micLevel,
  ttsLevel,
}: {
  pipelineState: PipelineStateName;
  micLevel: number;
  ttsLevel: number;
}) {
  const ringsRef = useRef<THREE.Group>(null);
  const particlesRef = useRef<THREE.Points>(null);

  const shaderMat = useMemo(
    () =>
      new THREE.ShaderMaterial({
        vertexShader: CORE_VERT,
        fragmentShader: CORE_FRAG,
        transparent: true,
        uniforms: {
          uTime: { value: 0 },
          uEnergy: { value: 0 },
          uColor: { value: new THREE.Color("#00E5FF") },
          uAccent: { value: new THREE.Color("#E6FBFF") },
        },
      }),
    []
  );

  const particleGeo = useMemo(() => {
    const count = 1600;
    const positions = new Float32Array(count * 3);
    for (let i = 0; i < count; i++) {
      const r = 1.35 + Math.random() * 0.95;
      const theta = Math.random() * Math.PI * 2;
      const phi = Math.acos(2 * Math.random() - 1);
      positions[i * 3] = r * Math.sin(phi) * Math.cos(theta);
      positions[i * 3 + 1] = r * Math.sin(phi) * Math.sin(theta);
      positions[i * 3 + 2] = r * Math.cos(phi) * 0.35;
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.BufferAttribute(positions, 3));
    return geo;
  }, []);

  const ringSpecs = useMemo(
    () => [
      { radius: 0.92, tube: 0.014, speed: 0.5, arc: Math.PI * 1.45, tilt: [0.2, 0.1, 0] },
      { radius: 1.12, tube: 0.012, speed: -0.7, arc: Math.PI * 1.15, tilt: [-0.25, 0.2, 0.3] },
      { radius: 1.32, tube: 0.01, speed: 0.95, arc: Math.PI * 1.65, tilt: [0.15, -0.3, 0.8] },
      { radius: 1.54, tube: 0.009, speed: -0.45, arc: Math.PI * 1.25, tilt: [-0.1, 0.15, 1.4] },
      { radius: 1.75, tube: 0.008, speed: 0.35, arc: Math.PI * 1.8, tilt: [0.05, -0.1, 2.0] },
    ],
    []
  );

  useFrame((state, delta) => {
    const energy = Math.max(micLevel, ttsLevel);
    const t = state.clock.elapsedTime;
    shaderMat.uniforms.uTime.value = t;
    shaderMat.uniforms.uEnergy.value = THREE.MathUtils.lerp(
      shaderMat.uniforms.uEnergy.value,
      energy,
      0.25
    );

    const isLockdown = pipelineState === "lockdown";
    const isThinking = pipelineState === "thinking";
    const isSpeaking = pipelineState === "speaking";
    const isListening = pipelineState === "listening";

    const targetColor = isLockdown
      ? new THREE.Color("#FF2E4D")
      : isThinking
        ? new THREE.Color("#FFB020")
        : new THREE.Color("#00E5FF");
    const targetAccent = isSpeaking
      ? new THREE.Color("#FFFFFF")
      : isLockdown
        ? new THREE.Color("#FF8899")
        : new THREE.Color("#E6FBFF");

    shaderMat.uniforms.uColor.value.lerp(targetColor, 0.12);
    shaderMat.uniforms.uAccent.value.lerp(targetAccent, 0.12);

    const speedMult = isLockdown ? 0.05 : isThinking ? 2.8 : isListening || isSpeaking ? 1.6 : 0.7;

    if (ringsRef.current) {
      ringsRef.current.children.forEach((child, idx) => {
        const spec = ringSpecs[idx];
        child.rotation.z += delta * spec.speed * speedMult;
        const scaleTarget = isListening ? 0.92 + energy * 0.16 : 1.0 + energy * 0.12;
        child.scale.setScalar(THREE.MathUtils.lerp(child.scale.x, scaleTarget, 0.18));
      });
    }
    if (particlesRef.current) {
      particlesRef.current.rotation.z -= delta * 0.18 * speedMult;
    }
  });

  const ringColor =
    pipelineState === "lockdown"
      ? "#FF2E4D"
      : pipelineState === "thinking"
        ? "#FFB020"
        : "#00E5FF";

  return (
    <>
      <ambientLight intensity={0.4} />
      <mesh material={shaderMat}>
        <icosahedronGeometry args={[0.58, 5]} />
      </mesh>
      <group ref={ringsRef}>
        {ringSpecs.map((spec, idx) => (
          <mesh key={idx} rotation={spec.tilt as [number, number, number]}>
            <torusGeometry args={[spec.radius, spec.tube, 12, 96, spec.arc]} />
            <meshBasicMaterial color={ringColor} transparent opacity={0.82 - idx * 0.08} />
          </mesh>
        ))}
      </group>
      <points ref={particlesRef} geometry={particleGeo}>
        <pointsMaterial
          color={ringColor}
          size={0.025}
          transparent
          opacity={0.58}
          sizeAttenuation
        />
      </points>
      <EffectComposer>
        <Bloom intensity={0.9} luminanceThreshold={0.2} luminanceSmoothing={0.65} mipmapBlur />
      </EffectComposer>
    </>
  );
}

class WebGLBoundary extends React.Component<
  { fallback: React.ReactNode; children: React.ReactNode },
  { hasError: boolean }
> {
  state = { hasError: false };
  static getDerivedStateFromError() {
    return { hasError: true };
  }
  render() {
    return this.state.hasError ? this.props.fallback : this.props.children;
  }
}

export const ArcReactorCore: React.FC<CoreProps> = ({
  pipelineState,
  micLevel,
  ttsLevel,
  paused = false,
  size = 240,
}) => {
  const energy = Math.max(micLevel, ttsLevel);
  const color =
    pipelineState === "lockdown"
      ? "#FF2E4D"
      : pipelineState === "thinking"
        ? "#FFB020"
        : "#00E5FF";

  const svgFallback = (
    <div
      data-testid="arc-reactor-fallback"
      style={{ width: size, height: size }}
      className="relative flex items-center justify-center"
    >
      <svg viewBox="0 0 200 200" className="w-full h-full">
        <circle
          cx="100"
          cy="100"
          r={42 + energy * 12}
          fill={color}
          fillOpacity={0.25 + energy * 0.4}
          stroke={color}
          strokeWidth="2.5"
        />
        <circle
          cx="100"
          cy="100"
          r="66"
          fill="none"
          stroke={color}
          strokeWidth="2"
          strokeDasharray="34 12"
        />
        <circle
          cx="100"
          cy="100"
          r="84"
          fill="none"
          stroke={color}
          strokeOpacity="0.65"
          strokeWidth="1.5"
          strokeDasharray="18 8"
        />
      </svg>
    </div>
  );

  // JSDOM / headless test environments lack WebGL2 context
  const canWebGL =
    typeof window !== "undefined" &&
    typeof WebGLRenderingContext !== "undefined" &&
    !/jsdom/i.test(navigator.userAgent);

  if (!canWebGL) return svgFallback;

  return (
    <WebGLBoundary fallback={svgFallback}>
      <div style={{ width: size, height: size }} className="relative">
        <Canvas
          frameloop={paused ? "demand" : "always"}
          camera={{ position: [0, 0, 4.4], fov: 44 }}
          gl={{ alpha: true, antialias: true, powerPreference: "high-performance" }}
          onCreated={({ gl }) => gl.setClearColor(0x000000, 0)}
        >
          <ReactorScene pipelineState={pipelineState} micLevel={micLevel} ttsLevel={ttsLevel} />
        </Canvas>
      </div>
    </WebGLBoundary>
  );
};
