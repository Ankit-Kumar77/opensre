# Standalone deployment

Run the [custom CLI](docs/custom-investigations.mdx) directly in the source checkout.
The container also runs the CLI and exposes no ports.

~~~sh
docker build -t opensre-custom .
docker run --rm --network=none opensre-custom --help
~~~

For a persistent configuration, mount a private writable volume at
`/home/opensre/.opensre-custom`. Use an interactive terminal for setup.
Provide credentials at runtime and never copy local secrets into an image.
For scheduled jobs, use `opensre cron start --service` in a separate process.
