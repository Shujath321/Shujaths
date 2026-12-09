/** @type {import('tailwindcss').Config} */
module.exports = {
  content: [
    "./src/**/*.{html,ts}",
  ],
  theme: {
    extend: {
      colors: {
        duet: {
          dark: '#1e2022',
          header: '#202224',
          sidebar: '#292b2d',
          sidebarHover: '#383b3e',
          sidebarActive: '#44484c',
          panel: '#858585',
          panelDark: '#35383c',
          bg: '#e9ecef',
          mainBg: '#777777',
          blue: '#1683d8',
          cyan: '#19b9d5',
          green: '#8ee58a',
          border: '#3f4347'
        }
      }
    },
  },
  plugins: [],
}
