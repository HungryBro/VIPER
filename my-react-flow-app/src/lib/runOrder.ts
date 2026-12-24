// The sequence "run all" (the Start button) takes the nodes in.
import { nodeSpec } from './nodeCatalog';

/**
 * A node comes after every node it gets a wire from. Among the nodes that are ready, the lowest
 * `order` of the type goes first, then the one that comes first in `nodes`.
 *
 * A wire to or from a node that is not there is ignored. When a loop leaves no node ready, the
 * rest follow by `order`. Neither argument is changed.
 */
export function runOrder<T extends { id: string; type?: string }>(
  nodes: readonly T[],
  edges: ReadonlyArray<{ source: string; target: string }>,
): T[] {
  const rank = (node: T) => nodeSpec(node.type)?.order ?? 100;
  const left = [...nodes].sort((a, b) => rank(a) - rank(b));
  const ids = new Set(left.map((node) => node.id));
  const wires = edges.filter((edge) => ids.has(edge.source) && ids.has(edge.target));
  /** How many wires each node still waits for. */
  const waiting = new Map<string, number>();
  for (const wire of wires) waiting.set(wire.target, (waiting.get(wire.target) ?? 0) + 1);

  const sequence: T[] = [];
  while (left.length > 0) {
    const ready = left.findIndex((node) => !waiting.get(node.id));
    if (ready < 0) return [...sequence, ...left]; // a loop
    const [node] = left.splice(ready, 1);
    sequence.push(node);
    for (const wire of wires) {
      if (wire.source === node.id) waiting.set(wire.target, waiting.get(wire.target)! - 1);
    }
  }
  return sequence;
}
