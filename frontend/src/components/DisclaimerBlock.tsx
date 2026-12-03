export function DisclaimerBlock({ text }: { text: string }) {
  return (
    <div className="info-banner" style={{ marginTop: 12 }}>
      {text}
    </div>
  );
}