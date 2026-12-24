//src/lib/runners/frequency.tsx
import { abs, runFrequencyNode } from '../api';
import { FREQUENCY_NODES } from '../frequencyNodes';
import { producesNoImage } from '../nodeCatalog';
import type { Edge } from 'reactflow';
import { findInputImage, type RFNode, type SetNodes } from './utils';

export async function runFrequency(node: RFNode, setNodes: SetNodes, nodes: RFNode[], edges: Edge[]) {
  const spec = FREQUENCY_NODES[node.type ?? ''];
  const incoming = edges.filter((e) => e.target === node.id);
  if (incoming.length === 0) throw new Error('No input connection (Please connect an Image source).');

  const prevNode = nodes.find((n) => n.id === incoming[0].source);
  if (prevNode && producesNoImage(prevNode.type)) {
    const tool = prevNode.data.label || prevNode.type;
    throw new Error(`Invalid Input: ${spec.title} requires an Image source, not a '${tool}' result.`);
  }

  const imagePath = findInputImage(node.id, nodes, edges);
  if (!imagePath) throw new Error('No input image found (Please check connection or run parent node).');

  const params = (node.data.payload?.params ?? {}) as Record<string, unknown>;
  const resp = await runFrequencyNode(spec.endpoint, { image_path: imagePath, ...params });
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
