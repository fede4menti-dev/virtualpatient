/**
 * The regimen timeline of the brief (§4): one lane per medicine, zoomable, a dose can be
 * clicked to edit and dragged (or moved with the arrow keys) to change its time. It is the
 * app's DoseTimeline; editing turns on when ``onEditDose`` or ``onMoveDose`` is given.
 */
export {
  DoseTimeline as RegimenTimeline,
  type TimelineLine,
} from "../components/DoseTimeline";
