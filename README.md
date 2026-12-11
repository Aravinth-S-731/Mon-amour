# Mon-amour

## Login setup

The login screen uses a fixed six-digit PIN by default. Set `LOGIN_PIN` to a six-digit value in the local `.env` file or in the PythonAnywhere app environment. The existing code remains available through **Use backup code**. Five failed attempts from the same client address trigger a 15-minute lockout; its SQLite state is stored in `instance/login_attempts.sqlite3`.

The app also uses `SECRET_KEY` to sign login sessions. Set it to a long, random value in both environments, keep it private, and restart the app after changing either setting. The existing `.env` file is ignored by Git.

🏮 1. Lantern at Sunset
“She lets go of worries like lanterns on water —
quietly, one by one, lighting up the dusk.
In her presence, the sky doesn't just glow…
it listens, softens, and remembers how to hope.”

✨ 2. Turning in Stardust
“Every step she takes feels like a secret spell —
not loud, just full of quiet wonder.
The stars don't fall around her.
They follow — gently, respectfully, like students of her soul.”

🍃 3. Streamside Serenity
“She doesn't need words to calm the world —
just the silence between heartbeats.
There’s wisdom in how she watches the water,
as if it tells her things others never stay still enough to hear.”

☔ 4. Umbrella in Rain
“When storms come, she doesn’t flinch.
She stands — umbrella steady, eyes open.
Not because she isn’t afraid,
but because she’s learned to carry peace, not panic.”

🌼 5. Field of Blossoms
“She is not just part of nature —
she’s where it softens.
A breeze in her hair, a thousand flowers around —
yet still, she is the most gentle thing in the field.”

🌾 6. Golden Saree Glow
“She doesn’t just wear tradition —
she becomes it, gracefully and unspoken.
In every fold of fabric, there’s a past she honors,
and a future she dares to walk into, quietly brave.”

🌈 7. Rainbow Skip
“She moves like a breeze that forgot it had limits —
wild, laughing, uncontained.
Even when the world weighs heavy,
she finds the light enough to skip across.”

🌤️ 8. Sky & Grass Whisper
“The sky opens wider when she looks at it —
like it knows she understands its moods.
Her smile is half curiosity, half quiet rebellion.
Like someone who chooses freedom… gently.”


<!-- Polished version -->
🏮 1. Lantern at Sunset
You have this way of letting go of things, slowly, without drama 🕊️.
Like, one by one — and somehow, everything around you just feels calmer after 🌅.
Being near you doesn’t just feel peaceful, it makes things feel possible again ✨.

✨ 2. Turning in Stardust
Sometimes when you walk or talk about things you love 🌙,
it’s like you're in your own quiet rhythm.
Not loud, not trying to be seen — but still, people notice 🌟.
There’s something really rare about that.

🍃 3. Streamside Serenity
You don’t even have to say much — just being there makes it feel okay 🍃.
I’ve watched how you pause, how you listen to even small things 💧.
You understand more than you say — and that’s something I really admire 🤍.

☔ 4. Umbrella in Rain
Even when things aren’t great, you don’t panic ☁️.
You take it in, breathe through it, and just keep going ☔.
It’s not about being strong all the time — it’s the way you handle it,
like you somehow know storms won’t last forever 🌧️.

🌼 5. Field of Blossoms
You’re not someone who tries to stand out — but you do anyway 🌼.
The way you move, talk, laugh — it just makes the space around you feel lighter 🌸.
That kind of ease is rare, and honestly, really beautiful 🍃.

🌾 6. Golden Saree Glow
There’s something beautiful in the way you carry yourself 🌾.
Not loud or for show — just that quiet confidence.
Like you know where you come from, and you're not in a rush 🪷.
That calmness... it stands out ✨.

🌈 7. Rainbow Skip
You have these random moments where you just light up 🌈.
Your laugh, or the way you react to silly things — it's pure 💖.
That energy? It pulls people in without trying 🎈.

🌤️ 8. Sky & Grass Whisper
I don’t know if you realise this — but when you talk 🌤️,
the way you think, your questions, your randomness — it’s refreshing 🍃.
You don’t try to fit into anything.
You’re just... you. And that’s exactly what makes it all work 🌀.