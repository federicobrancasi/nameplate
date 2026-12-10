// A worker thread of simulate.mjs: computes the forces of one slice of the flock each step (boids.mjs forces()).
// ctrl (shared Int32Array): [0] step counter the main thread bumps, [1] slices done this step, [2] 1 = stop.
import { workerData } from 'node:worker_threads';
import { MODEL, forces } from './boids.mjs';

const { S, ctrl, i0, i1 } = workerData;
let seen = 0;
for (;;) {
	Atomics.wait(ctrl, 0, seen);
	seen = Atomics.load(ctrl, 0);
	if (Atomics.load(ctrl, 2)) break;
	forces(MODEL, S, i0, i1);
	Atomics.add(ctrl, 1, 1);
	Atomics.notify(ctrl, 1);
}
