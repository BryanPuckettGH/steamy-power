// Something for the graphics to draw, in the middle of a test that measures what that costs.
import { useEffect, useRef, useState } from "react";

const SHADER = `precision highp float;
uniform float t; uniform int n;
void main() {
  vec2 p = gl_FragCoord.xy / 256.0 - 1.0; float a = t;
  for (int i = 0; i < 4000; i++) { if (i >= n) break; p = abs(fract(p * 1.3 + sin(a + p.yx)) - 0.5); a += p.x * 0.01; }
  gl_FragColor = vec4(p.x + 0.4, p.y, 0.6 - p.x, 1.0);
}`;
/** Milliseconds a picture may take: the rest of the screen, and Stop, have to go on working. */
const LIGHT_MS = 5, HEAVY_MS = 24;

/** Work for the graphics. It gets harder until a picture takes long enough, and never harder than that. */
export function Heavy({ level, drawn }: { level: number; drawn: { current: boolean } }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const [no, setNo] = useState(false);
  // The same picture goes on when it gets heavier. A canvas gives its drawing context only once: after it was
  // given back, everything asked of it is null, and that took the whole page down on a real Legion Go.
  const wanted = useRef(level);
  wanted.current = level;
  useEffect(() => {
    try {
      return start();
    } catch (e) {
      console.error("Steamy Power: the graphics test could not draw", e);
      setNo(true);
    }
  }, []);
  const start = () => {
    const gl = canvas.current?.getContext("webgl", { powerPreference: "high-performance" });
    const program = gl?.createProgram();
    if (!gl || !program) return setNo(true);
    for (const [kind, text] of [[gl.VERTEX_SHADER, "attribute vec2 a; void main() { gl_Position = vec4(a, 0.0, 1.0); }"], [gl.FRAGMENT_SHADER, SHADER]] as const) {
      const shader = gl.createShader(kind);
      if (!shader) return setNo(true);
      gl.shaderSource(shader, text);
      gl.compileShader(shader);
      gl.attachShader(program, shader);
    }
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) return setNo(true);
    gl.useProgram(program);
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
    const corner = gl.getAttribLocation(program, "a");
    gl.enableVertexAttribArray(corner);
    gl.vertexAttribPointer(corner, 2, gl.FLOAT, false, 0, 0);
    const pixel = new Uint8Array(4);
    let work = 20, frame = 0;
    const draw = (now: number) => {
      if (gl.isContextLost()) {
        drawn.current = false;
        return setNo(true);
      }
      const began = performance.now();
      gl.uniform1f(gl.getUniformLocation(program, "t"), now / 1000);
      gl.uniform1i(gl.getUniformLocation(program, "n"), Math.round(work));
      gl.drawArrays(gl.TRIANGLES, 0, 3);
      gl.readPixels(0, 0, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, pixel);      // waits until it is really drawn
      const took = performance.now() - began, goal = wanted.current > 1 ? HEAVY_MS : LIGHT_MS;
      work = Math.max(5, Math.min(4000, work * Math.max(0.5, Math.min(1.2, goal / Math.max(1, took)))));
      drawn.current = true;
      frame = requestAnimationFrame(draw);
    };
    frame = requestAnimationFrame(draw);
    return () => {
      cancelAnimationFrame(frame);
      drawn.current = false;
      gl.getExtension("WEBGL_lose_context")?.loseContext();
    };
  };
  return no ? <div className="sl-note">This page can't draw it.</div> : <canvas ref={canvas} width={512} height={512} style={{ width: "100%", height: 120, marginTop: 10, borderRadius: 8 }} />;
}
