# Begin loading Home during the startup overlay

With a saved sign-in, Kodi validates the server session while opening the existing loading
overlay. Once Arc confirms the profile, Kodi reads the profile's Home preferences and requests
Continue Watching before loading the other rows. A hidden Continue Watching row stays hidden.
The first Home window reuses the startup response if it still matches the row.

The profile picker, PIN handling and retry screens remain part of the normal flow. If the early
shelf request fails, Home retries through its normal row loader. Debug logging records the time
from the add-on's Python entry point to focus on the first Home card.
