/** Tracks which investigation graph response may replace the canvas. */
export class GraphRequestGate {
  private activeId: string | null = null;
  private latestToken = 0;

  activate(investigationId: string): void {
    this.activeId = investigationId;
    this.latestToken += 1;
  }

  deactivate(investigationId: string): void {
    if (this.activeId === investigationId) {
      this.activeId = null;
      this.latestToken += 1;
    }
  }

  begin(investigationId: string): number | null {
    if (this.activeId !== investigationId) {
      return null;
    }
    this.latestToken += 1;
    return this.latestToken;
  }

  accepts(token: number, investigationId: string): boolean {
    return token === this.latestToken && this.activeId === investigationId;
  }
}
