//src/lib/runners/frequency.tsx
import { abs, runFrequencyNode } from '../api';
import { FREQUENCY_NODES, type FrequencyNodeSpec } from '../frequencyNodes';
import { producesNoImage } from '../nodeCatalog';
import type { Edge } from 'reactflow';
import { findInputImage, type RFNode, type SetNodes } from './utils';

/** The picture on each input, under the name the route takes it by. */
function pictures(spec: FrequencyNodeSpec, node: RFNode, nodes: RFNode[], edges: Edge[]): Record<string, string> {
  const wires = edges.filter((e) => e.target === node.id);
  const inputs = spec.inputs ?? [{ field: 'image_path', label: '' }];
  return Object.fromEntries(inputs.map(({ field }, i) => {
    // Two inputs: by the handle the wire is on, never by the order the wires were drawn.
    const feeding = spec.inputs ? wires.filter((e) => e.targetHandle === `input${i + 1}`).slice(0, 1) : wires;
    if (feeding.length === 0) {
      throw new Error(spec.inputs
        ? `Connect a picture to both inputs: ${spec.inputs.map((input) => input.label).join(' and ')}.`
        : 'No input connection (Please connect an Image source).');
    }

    const prevNode = nodes.find((n) => n.id === feeding[0].source);
    if (prevNode && producesNoImage(prevNode.type)) {
      const tool = prevNode.data.label || prevNode.type;
      throw new Error(`Invalid Input: ${spec.title} requires an Image source, not a '${tool}' result.`);
    }

    const path = findInputImage(node.id, nodes, feeding);
    if (!path) throw new Error('No input image found (Please check connection or run parent node).');
    return [field, path];
  }));
}

export async function runFrequency(node: RFNode, setNodes: SetNodes, nodes: RFNode[], edges: Edge[]) {
  const spec = FREQUENCY_NODES[node.type ?? ''];
  const images = pictures(spec, node, nodes, edges);

  const params = (node.data.payload?.params ?? {}) as Record<string, unknown>;
  const resp = await runFrequencyNode(spec.endpoint, { ...images, ...params });
  const picture = abs(resp.image_url);

  setNodes((nds) =>
    nds.map((x) =>
      x.id === node.id
        ? {
            ...x,
            data: {
              ...x.data,
              status: 'success',
              description: `Done (${resp.width} x ${resp.height})`,
              payload: {
                ...(x.data.payload || {}),
                params,
                // What this picture was made with: the node says so when the settings have moved on.
                ran_params: params,
                // Fourier Combine: [width, height] the second picture had before it was resized.
                resized_from: resp.resized_from,
                json: resp,
                json_url: resp.json_url,
                json_path: resp.json_path,
                result_image_url: picture,
                preview_url: picture,
                output: { image_url: picture, json_url: resp.json_url },
                result: { image: picture, preview: picture, json: resp.json_path },
              },
            },
          }
        : x,
    ),
  );
}
