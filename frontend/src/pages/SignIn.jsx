import { Icon, Logo } from "../components/ui";

export default function SignIn({ setup, error }) {
  const configured = setup?.spotify_configured;
  return (
    <div className="signin">
      <div className="signin__bars" aria-hidden="true">
        {Array.from({ length: 28 }, (_, i) => (
          <span key={i} style={{ "--i": i, "--h": 20 + ((i * 37) % 70) }} />
        ))}
      </div>
      <div className="signin__panel">
        <Logo size={40} animated />
        <h1>
          Your listening,
          <br />
          <em>all of it.</em>
        </h1>
        <p className="signin__lede">
          Sonus keeps every play you make on Spotify, years of it, and turns it into something you can explore: your top artists in any week, the hours you listen, the streaks you keep.
        </p>
        {error && (
          <div className="note note--error" role="alert">
            <Icon name="warning" />
            <span>{error}</span>
          </div>
        )}
        {setup && !configured ? (
          <div className="setupsteps">
            <h2>One-time setup</h2>
            <ol>
              <li>
                Create an app at{" "}
                <a href="https://developer.spotify.com/dashboard" target="_blank" rel="noreferrer">
                  developer.spotify.com/dashboard
                </a>
                .
              </li>
              <li>
                Add the Redirect URI <code>{setup.redirect_uri}</code> and tick “Web API”.
              </li>
              <li>
                Put its Client ID and secret in <code>.env</code> as <code>SPOTIFY_CLIENT_ID</code> and <code>SPOTIFY_CLIENT_SECRET</code>, then restart <code>python run.py</code>.
              </li>
            </ol>
          </div>
        ) : (
          <a className="btn btn--primary btn--lg" href="/api/auth/login">
            <SpotifyGlyph /> Sign in with Spotify
          </a>
        )}
        <p className="signin__fine">
          Sonus reads your recently played tracks and top items. It can't play, change or post anything. While the Spotify app is in Development Mode, only accounts on its allowlist can sign in.
        </p>
      </div>
    </div>
  );
}

function SpotifyGlyph() {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true">
      <circle cx="12" cy="12" r="11" fill="currentColor" opacity=".18" />
      <path d="M6.5 9.3c3.7-1.1 8-.8 11.2 1M7.2 12.4c3-.8 6.4-.5 9 .9M7.9 15.3c2.4-.6 4.9-.4 6.9.7" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" fill="none" />
    </svg>
  );
}
