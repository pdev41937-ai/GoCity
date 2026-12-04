const artPath = '/assets/role-selection';

export function CityScene({ vehicle = 'both' }: { vehicle?: 'car' | 'rider' | 'both' }) {
  return <div className="role-scene" aria-hidden="true">
    <img className="role-scene-skyline" src={`${artPath}/city-skyline.webp`} alt="" />
    <img className="role-scene-road" src={`${artPath}/city-road.webp`} alt="" />
    {vehicle !== 'rider' && <img className="role-scene-vehicle role-scene-car" src={`${artPath}/road-car.webp`} alt="" />}
    {vehicle !== 'car' && <img className="role-scene-vehicle role-scene-rider" src={`${artPath}/road-rider.webp`} alt="" />}
  </div>;
}
