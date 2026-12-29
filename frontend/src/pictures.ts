// What each manim class looks like, for the library's tiles (scripts/object_pictures.py draws them with manim).
import type { CSSProperties } from 'react';
import sheet from './assets/objects.webp';
import index from './assets/objects.json';

const at = new Map(index.names.map((n, i) => [n, i]));
const rows = Math.ceil(index.names.length / index.columns);

/** The style that shows a class's picture (none: the class has no picture, e.g. one of the project's own). */
export function pictureOf(name: string): CSSProperties | undefined {
  const i = at.get(name);
  if (i === undefined) return undefined;
  const { width: w, height: h, columns } = index;
  return {
    width: w, height: h, backgroundImage: `url(${sheet})`, backgroundSize: `${w * columns}px ${h * rows}px`,
    backgroundPosition: `${-(i % columns) * w}px ${-Math.floor(i / columns) * h}px`,
  };
}
