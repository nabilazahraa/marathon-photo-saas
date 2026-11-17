/** Original decorative track illustration; no participant photos or data. */
export function RaceArtwork() {
  return (
    <div className="race-art" aria-hidden="true">
      <div className="art-topline"><span>EVERY FINISH HAS A STORY</span><span>MP / 01</span></div>
      <svg className="track-art" viewBox="0 0 520 430" fill="none">
        <g transform="rotate(-28 260 215)" stroke="#d9f58b" strokeWidth="1.5">
          {[0, 1, 2, 3, 4, 5].map((lane) => (
            <rect key={lane} x={95 - lane * 22} y={95 - lane * 22} width={330 + lane * 44} height={175 + lane * 44} rx={87.5 + lane * 22} />
          ))}
          <path d="M260-30v125M260 270v145" strokeDasharray="4 7" opacity=".6" />
          <path d="M292 270v125" strokeWidth="9" />
          <path d="M292 270v125" stroke="#19483d" strokeWidth="9" strokeDasharray="7 7" />
        </g>
        <circle cx="324" cy="112" r="10" fill="#d9f58b" stroke="#19483d" strokeWidth="5" />
        <circle cx="324" cy="112" r="20" stroke="#d9f58b" strokeOpacity=".4" />
        <path d="m324 112 40-44h70" stroke="#d9f58b" strokeOpacity=".6" />
        <text x="375" y="58" fill="#d9f58b" fontSize="10" fontFamily="monospace" letterSpacing="2">YOUR MOMENT</text>
      </svg>
      <div className="finish-ticket">
        <span className="ticket-label">A LITTLE PROOF YOU DID THAT.</span>
        <span className="ticket-title">YOU SHOWED UP<span>YOU MADE IT.</span></span>
        <div className="ticket-bottom"><span>START → FINISH → FOREVER</span><svg width="56" height="18" viewBox="0 0 56 18"><path d="M0 0h7v6H0Zm14 0h7v6h-7Zm14 0h7v6h-7Zm14 0h7v6h-7ZM7 6h7v6H7Zm14 0h7v6h-7Zm14 0h7v6h-7Zm14 0h7v6h-7ZM0 12h7v6H0Zm14 0h7v6h-7Zm14 0h7v6h-7Zm14 0h7v6h-7Z" fill="currentColor" /></svg></div>
      </div>
      <div className="art-bottomline"><span>THE DISTANCE IS YOURS.</span><span>THE MEMORY, TOO. ↗</span></div>
    </div>
  );
}
