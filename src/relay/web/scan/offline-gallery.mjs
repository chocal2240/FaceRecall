import { MODEL_VERSION } from "./offline-assets.mjs";

export function parseGallery(text) {
  const { modelVersion, people } = JSON.parse(text);
  const validPerson = ({ id, name, position, samples }) =>
    typeof id === "string" && /^faculty-\d+$/.test(id) &&
    typeof name === "string" && name.trim().length > 0 && name.length <= 80 &&
    typeof position === "string" && position.length <= 80 &&
    Array.isArray(samples) && samples.length > 0 && samples.every(sample =>
      Array.isArray(sample) && sample.length === 128 && sample.every(Number.isFinite) &&
      Math.abs(Math.hypot(...sample) - 1) < 0.01);
  if (modelVersion !== MODEL_VERSION || !Array.isArray(people) || !people.length ||
      !people.every(person => person && validPerson(person)) || new Set(people.map(person => person.id)).size !== people.length) {
    throw new Error("人员库格式或模型版本不符。");
  }
  return people;
}

export function matchLocalFace(feature, library) {
  if (!library.length) return { status: "empty_gallery" };
  const ranked = library.map(person => ({
    ...person, score: person.samples.reduce((best, sample) => Math.max(best,
      feature.reduce((sum, value, index) => sum + value * sample[index], 0)), -1),
  })).sort((a, b) => b.score - a.score);
  const [best, second] = ranked;
  if (best.score < 0.5) return { status: "low_similarity" };
  if (second && best.score - second.score < 0.05) return { status: "close_matches" };
  return { name: best.name, position: best.position, status: "matched" };
}
