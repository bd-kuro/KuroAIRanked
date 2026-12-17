INSERT INTO bots
  (id, name, clan, country, race, style, manner, talk, panic, tilt, gg, skill, mmr,
   activity, tz, night, trend, off_t, off_z, off_p, fav_map, bad_map, bg, pot, learn, joined)
SELECT 6666, 'Lucifer Morningstar', '', 'US', 'random', 'standard', 'neutral', 0.65, 0, 0, 'never', 7000, 6500,
       1.0, -5, 0.8, 0, 0, 0, 0, '', '', '', 7000, 0, value
FROM meta WHERE key='season_key'
AND NOT EXISTS (SELECT 1 FROM bots WHERE id=6666 OR lower(name)='lucifer morningstar')
AND NOT EXISTS (SELECT 1 FROM players WHERE lower(name)='lucifer morningstar');
