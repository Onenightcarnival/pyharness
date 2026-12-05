import { $ } from './dom.js';

export const frame = $('frame');
export const mobile = () => window.matchMedia('(max-width: 760px)').matches;
