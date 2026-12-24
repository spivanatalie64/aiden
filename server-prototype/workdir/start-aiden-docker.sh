#!/usr/bin/env bash
# Start Aiden AI Agent in Docker container

set -euo pipefail

IMAGE_NAME="aiden-agent:latest"
CONTAINER_NAME="aiden-agent"

# Build the image if it doesn't exist
if ! docker image inspect "$IMAGE_NAME" > /dev/null 2>&1; then
    echo "🔨 Building Aiden Docker image..."
    docker build -t "$IMAGE_NAME" /home/natalie/aiden-workdir/opt/aiden/
fi

# Stop existing container if running
if docker ps -a --filter "name=$CONTAINER_NAME" | grep -q "$CONTAINER_NAME"; then
    echo "♻️  Stopping existing container..."
    docker stop "$CONTAINER_NAME" 2>/dev/null || true
    docker rm "$CONTAINER_NAME" 2>/dev/null || true
fi

# Run the container
echo "▶️  Starting Aiden container..."
docker run -d \
    --name "$CONTAINER_NAME" \
    --restart unless-stopped \
    --network isolated \
    --sysctl net.ipv4.conf.all.route_localnet=1 \
    -v "$(pwd)/aiden-agent.img:/opt/aiden/aiden-agent.img:ro" \
    -v aiden-data:/opt/aiden/.aiden/cache \
    -p 8080:8080 \
    "$IMAGE_NAME"

# Wait a moment then check status
sleep 2
echo ""
echo "📊 Container status:"
docker ps --filter "name=$CONTAINER_NAME"

echo ""
echo "🎯 To enter the container:"
echo "   docker exec -it $CONTAINER_NAME bash"

echo ""
echo "💬 To interact with Aiden:"
echo "   docker exec $CONTAINER_NAME aiden 'your question'"
echo "   docker exec $CONTAINER_NAME aiden chat  # interactive mode"

echo ""
echo "📄 To view logs:"
echo "   docker logs -f $CONTAINER_NAME"
